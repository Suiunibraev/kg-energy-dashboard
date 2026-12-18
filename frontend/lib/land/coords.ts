/**
 * Parse a typed coordinate query (search box) into [lon, lat].
 *
 * People write latitude first. Accepted forms (case-insensitive):
 *   "42.87, 74.59"   "42.87 74.59"   "42.87N 74.59E"   "N42.87 E74.59"   "74.59E 42.87N"
 *   "42°52'12\"N 74°35'24\"E"   "42 52 12 N 74 35 24 E"   "42°52.2′ N, 74°35.4′ E"
 *   "-33.86, -60.5" (negative = south / west)
 * Hemisphere letters override the order. Anything else returns null so the caller can send
 * the text to a place-name geocoder.
 */
import type { LngLat } from "./types";

export interface CoordinateQueryResult {
  lngLat: LngLat;
  note?: string;
}

type Token =
  | { t: "num"; v: number; raw: string }
  | { t: "deg" | "min" | "sec" | "sep" }
  | { t: "hemi"; h: "N" | "S" | "E" | "W" };

function tokenize(text: string): Token[] | null {
  const s = text
    .trim()
    .toUpperCase()
    .replace(/[\u2212\u2013\u2014]/g, "-") // unicode minus / dashes
    .replace(/[º˚]/g, "°")
    .replace(/[′’‘`´]/g, "'")
    .replace(/[″“”]|''/g, '"');
  const tokens: Token[] = [];
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (/\s/.test(c)) { i++; continue; }
    const num = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)/.exec(s.slice(i));
    if (num) {
      tokens.push({ t: "num", v: Number(num[0]), raw: num[0] });
      i += num[0].length;
      continue;
    }
    if (c === "°") tokens.push({ t: "deg" });
    else if (c === "'") tokens.push({ t: "min" });
    else if (c === '"') tokens.push({ t: "sec" });
    else if (c === "," || c === ";" || c === "/") tokens.push({ t: "sep" });
    else if (c === "N" || c === "S" || c === "E" || c === "W") {
      // A hemisphere letter must stand alone (not part of a word such as "NARYN").
      if (i + 1 < s.length && /[A-Z]/.test(s[i + 1])) return null;
      tokens.push({ t: "hemi", h: c });
    } else return null;
    i++;
  }
  return tokens;
}

interface Component {
  parts: Token[]; // nums and unit markers
  hemi?: "N" | "S" | "E" | "W";
}

/** Split tokens into exactly two components, or null. */
function splitComponents(tokens: Token[]): Component[] | null {
  const seps = tokens.filter((t) => t.t === "sep").length;
  const hemis = tokens.filter((t) => t.t === "hemi");
  let groups: Token[][];

  if (seps > 1) return null;
  if (seps === 1) {
    const k = tokens.findIndex((t) => t.t === "sep");
    groups = [tokens.slice(0, k), tokens.slice(k + 1)];
  } else if (hemis.length > 0) {
    const prefix = tokens[0].t === "hemi";
    groups = [];
    let cur: Token[] = [];
    for (const t of tokens) {
      if (t.t === "hemi") {
        if (prefix) {
          if (cur.length) groups.push(cur);
          cur = [t];
        } else {
          cur.push(t);
          groups.push(cur);
          cur = [];
        }
      } else cur.push(t);
    }
    if (cur.length) groups.push(cur);
    if (groups.length === 1 && hemis.length === 1) {
      // One letter, e.g. "42.87 74.59E": split the numbers below as if no letters.
      return splitByNumbers(tokens);
    }
  } else {
    return splitByNumbers(tokens);
  }
  if (groups.length !== 2) return null;
  const comps: Component[] = [];
  for (const g of groups) {
    const hs = g.filter((t) => t.t === "hemi");
    if (hs.length > 1) return null;
    comps.push({ parts: g.filter((t) => t.t !== "hemi"), hemi: hs[0]?.t === "hemi" ? hs[0].h : undefined });
  }
  return comps;
}

/** No separator and at most one letter: split by degree markers or by number count. */
function splitByNumbers(tokens: Token[]): Component[] | null {
  const hemiIdx = tokens.findIndex((t) => t.t === "hemi");
  const hemiTok = hemiIdx >= 0 ? (tokens[hemiIdx] as { t: "hemi"; h: "N" | "S" | "E" | "W" }) : undefined;
  const body = tokens.filter((t) => t.t !== "hemi");
  const nums = body.filter((t) => t.t === "num").length;
  let k: number;
  const degIdx = body.map((t, i) => (t.t === "deg" ? i : -1)).filter((i) => i >= 0);
  if (degIdx.length === 2) {
    // Second component starts at the number labelled by the second degree sign.
    k = degIdx[1] - 1;
    if (body[k]?.t !== "num") return null;
  } else if (degIdx.length === 0 && (nums === 2 || nums === 4 || nums === 6)) {
    const per = nums / 2;
    let seen = 0;
    k = body.findIndex((t) => t.t === "num" && seen++ === per);
  } else return null;
  if (k <= 0 || k >= body.length) return null;
  const comps: Component[] = [{ parts: body.slice(0, k) }, { parts: body.slice(k) }];
  if (hemiTok) {
    // A single letter here is either a prefix of the first or a suffix of the second component.
    if (hemiIdx === 0) comps[0].hemi = hemiTok.h;
    else if (hemiIdx === tokens.length - 1) comps[1].hemi = hemiTok.h;
    else return null;
  }
  return comps;
}

/** Degrees (+ optional minutes, seconds) → signed decimal degrees, or null if malformed. */
function componentValue(c: Component): number | null {
  const nums: number[] = [];
  const raws: string[] = [];
  for (const t of c.parts) {
    if (t.t === "num") {
      nums.push(t.v);
      raws.push(t.raw);
      if (nums.length > 3) return null;
    } else if (t.t === "deg" || t.t === "min" || t.t === "sec") {
      // Marker must label the number just read, in order d, m, s.
      const pos = { deg: 1, min: 2, sec: 3 }[t.t];
      if (nums.length !== pos) return null;
    } else return null;
  }
  if (nums.length === 0) return null;
  const [d, m = 0, s = 0] = nums;
  if (nums.length >= 2) {
    // Minutes/seconds: unsigned, < 60; degrees then must be whole; minutes whole if seconds follow.
    if (raws.slice(1).some((r) => /^[+-]/.test(r))) return null;
    if (!Number.isInteger(d) || m >= 60 || s >= 60) return null;
    if (nums.length === 3 && !Number.isInteger(m)) return null;
  }
  const sign = raws[0].startsWith("-") ? -1 : 1;
  let v = sign * (Math.abs(d) + m / 60 + s / 3600);
  if (c.hemi) {
    if (sign < 0) return null; // "-42 S" is ambiguous
    if (c.hemi === "S" || c.hemi === "W") v = -v;
  }
  return Number.isFinite(v) ? v : null;
}

const isLat = (h?: string) => h === "N" || h === "S";
const isLon = (h?: string) => h === "E" || h === "W";

export function parseCoordinateQuery(text: string): CoordinateQueryResult | null {
  if (typeof text !== "string" || text.length > 100) return null;
  const tokens = tokenize(text);
  if (!tokens || tokens.filter((t) => t.t === "num").length < 2) return null;
  const comps = splitComponents(tokens);
  if (!comps || comps.length !== 2) return null;
  const a = componentValue(comps[0]);
  const b = componentValue(comps[1]);
  if (a === null || b === null) return null;
  const [ha, hb] = [comps[0].hemi, comps[1].hemi];

  let lat: number, lon: number;
  let note: string | undefined;
  if (ha || hb) {
    if (ha && hb && isLat(ha) === isLat(hb)) return null; // "42N 74N"
    const firstIsLat = ha ? isLat(ha) : isLon(hb);
    [lat, lon] = firstIsLat ? [a, b] : [b, a];
  } else {
    [lat, lon] = [a, b];
    if (Math.abs(a) > 90 && Math.abs(b) <= 90) {
      [lat, lon] = [b, a];
      note = "The first number cannot be a latitude, so it was read as longitude (longitude, latitude order).";
    }
  }
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
  const clean = (v: number) => (v === 0 ? 0 : v);
  return note ? { lngLat: [clean(lon), clean(lat)], note } : { lngLat: [clean(lon), clean(lat)] };
}
