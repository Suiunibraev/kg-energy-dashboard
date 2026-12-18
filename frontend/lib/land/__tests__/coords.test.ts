import { describe, expect, it } from "vitest";
import { parseCoordinateQuery } from "../coords";
import { formatLngLat } from "../format";

const ll = (text: string) => parseCoordinateQuery(text)?.lngLat;
const near = (text: string, lon: number, lat: number) => {
  const r = ll(text);
  expect(r, text).toBeDefined();
  expect(r![0]).toBeCloseTo(lon, 6);
  expect(r![1]).toBeCloseTo(lat, 6);
};

describe("parseCoordinateQuery — accepted forms (latitude first)", () => {
  it("decimal pairs with comma, space, semicolon", () => {
    expect(ll("42.87, 74.59")).toEqual([74.59, 42.87]);
    expect(ll("42.87 74.59")).toEqual([74.59, 42.87]);
    expect(ll("  42.87;74.59  ")).toEqual([74.59, 42.87]);
    expect(ll("42.87,74.59")).toEqual([74.59, 42.87]);
  });
  it("hemisphere suffixes and prefixes, any case", () => {
    expect(ll("42.87N 74.59E")).toEqual([74.59, 42.87]);
    expect(ll("42.87 n, 74.59 e")).toEqual([74.59, 42.87]);
    expect(ll("N42.87 E74.59")).toEqual([74.59, 42.87]);
    expect(ll("N 42.87, E 74.59")).toEqual([74.59, 42.87]);
  });
  it("hemisphere letters override the order", () => {
    expect(ll("74.59E 42.87N")).toEqual([74.59, 42.87]);
    expect(ll("E74.59 N42.87")).toEqual([74.59, 42.87]);
  });
  it("a single hemisphere letter fixes both roles", () => {
    expect(ll("42.87N 74.59")).toEqual([74.59, 42.87]);
    expect(ll("74.59E 42.87")).toEqual([74.59, 42.87]);
    expect(ll("42.87 74.59E")).toEqual([74.59, 42.87]);
  });
  it("south and west via letters or negative numbers", () => {
    expect(ll("34.6S 60.5W")).toEqual([-60.5, -34.6]);
    expect(ll("-34.6, -60.5")).toEqual([-60.5, -34.6]);
    expect(ll("−34.6, −60.5")).toEqual([-60.5, -34.6]); // unicode minus
  });
  it("DMS with symbols", () => {
    near(`42°52'12"N 74°35'24"E`, 74.59, 42.87);
    near(`42° 52' 12" N, 74° 35' 24" E`, 74.59, 42.87);
    near("42°52′12″N 74°35′24″E", 74.59, 42.87);
    near(`42°52'12" 74°35'24"`, 74.59, 42.87);
  });
  it("DMS separated by spaces", () => {
    near("42 52 12 N 74 35 24 E", 74.59, 42.87);
    near("42 52 12 74 35 24", 74.59, 42.87);
    near("34 36 0 S 60 30 0 W", -60.5, -34.6);
  });
  it("degrees and decimal minutes", () => {
    near("42°52.2'N 74°35.4'E", 74.59, 42.87);
    near("42 52.2 N 74 35.4 E", 74.59, 42.87);
  });
  it("round-trips formatLngLat output (decimal and DMS)", () => {
    near(formatLngLat([74.59012, 42.87461], "decimal"), 74.59012, 42.87461);
    const dms = parseCoordinateQuery(formatLngLat([74.59012, 42.87461], "dms"))!.lngLat;
    expect(Math.abs(dms[0] - 74.59012)).toBeLessThan(0.1 / 3600);
    expect(Math.abs(dms[1] - 42.87461)).toBeLessThan(0.1 / 3600);
  });
  it("swaps when the first number cannot be a latitude, with a note", () => {
    const r = parseCoordinateQuery("174.59, 42.87");
    expect(r?.lngLat).toEqual([174.59, 42.87]);
    expect(r?.note).toMatch(/longitude/);
    expect(parseCoordinateQuery("42.87, 74.59")?.note).toBeUndefined();
  });
});

describe("parseCoordinateQuery — rejected (sent to the place-name geocoder)", () => {
  it.each([
    "",
    "Bishkek",
    "Naryn 42",
    "Osh, Kyrgyzstan",
    "42.87",
    "42.87, 74.59, 100",
    "1, 2, 3",
    "42.87N 74.59N", // two latitudes
    "95, 200", // both out of range
    "42.87, 181", // longitude out of range
    "91N 74E", // latitude out of range with letters
    "42 61 0 N 74 0 0 E", // minutes ≥ 60
    "42 52 60 N 74 0 0 E", // seconds ≥ 60
    "42.5 30 N 74 0 E", // fractional degrees followed by minutes
    "-42.87S 74.59E", // sign and hemisphere together
    "12345 street",
  ])("%s → null", (text) => {
    expect(parseCoordinateQuery(text)).toBeNull();
  });
});
