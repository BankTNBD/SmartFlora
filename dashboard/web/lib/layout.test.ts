import { describe, expect, it } from "vitest";
import { clampPos, FLOOR, gridSlot, overlaps, scaleFor, toPos } from "./layout";

describe("grid slots", () => {
  it("puts up to four pots in two columns and more in three", () => {
    expect(gridSlot(0, 4)).toEqual([-0.8, -0.8]);
    expect(gridSlot(3, 4)).toEqual([0.8, 0.8]);
    expect(gridSlot(0, 1)).toEqual([0, 0]);
    expect(gridSlot(2, 9)[0]).toBeCloseTo(1.35);
  });
  it("never overlaps two pots of the same grid", () => {
    for (const n of [2, 4, 5, 9]) {
      const slots = Array.from({ length: n }, (_, i) => gridSlot(i, n));
      slots.forEach((s, i) => expect(overlaps(s, slots.filter((_, j) => j !== i), scaleFor(n))).toBe(false));
    }
  });
});

describe("moving a pot", () => {
  it("keeps it inside the walls, further in for a bigger pot", () => {
    const [x] = clampPos([99, 0], 1), [y] = clampPos([99, 0], 0.8);
    expect(x).toBeLessThan(FLOOR / 2);
    expect(y).toBeGreaterThan(x);
    expect(clampPos([-99, -99], 1)).toEqual([-x, -x]);
    expect(clampPos([0.3, -0.2], 1)).toEqual([0.3, -0.2]);
  });
  it("detects two pots touching", () => {
    expect(overlaps([0, 0], [[0.5, 0]], 1)).toBe(true);
    expect(overlaps([0, 0], [[1.5, 0]], 1)).toBe(false);
    expect(overlaps([0, 0], [], 1)).toBe(false);
  });
});

describe("saved positions", () => {
  it("accepts a number pair and clamps it onto the floor", () => {
    expect(toPos([0.5, -0.5])).toEqual([0.5, -0.5]);
    expect(toPos([50, 0])?.[0]).toBeLessThan(FLOOR / 2);
  });
  it("rejects anything else", () => {
    for (const v of [null, [1], [1, "2"], [NaN, 0], "x", [1, 2, 3]]) expect(toPos(v)).toBeNull();
  });
});
