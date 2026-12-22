import { describe, expect, it } from "vitest";
import { openLandChanges } from "./changes";

const settle = () => new Promise((r) => setTimeout(r, 50));

describe("land change notices between tabs", () => {
  it("tells every other tab, not the one that made the change, and stops after close", async () => {
    const a = openLandChanges("t-land");
    const b = openLandChanges("t-land");
    let inA = 0;
    let inB = 0;
    a.subscribe(() => inA++);
    b.subscribe(() => inB++);
    a.announce();
    await settle();
    expect([inA, inB]).toEqual([0, 1]);
    b.close();
    a.announce();
    await settle();
    expect(inB).toBe(1);
    a.close();
  });

  it("does nothing, and does not throw, where the browser has no BroadcastChannel", () => {
    const real = globalThis.BroadcastChannel;
    Object.assign(globalThis, { BroadcastChannel: undefined });
    try {
      const c = openLandChanges("t-none");
      c.subscribe(() => {});
      expect(() => { c.announce(); c.close(); }).not.toThrow();
    } finally {
      Object.assign(globalThis, { BroadcastChannel: real });
    }
  });
});
