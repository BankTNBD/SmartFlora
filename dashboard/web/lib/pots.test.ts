import { describe, expect, it } from "vitest";
import { badCount, isLive, moveBefore, moveBy, orderPots, valueOf, type Pot, isLeftover } from "./pots";
import { BUILTIN } from "./plants";
import { level, METRICS, rangeOf, STALE_MS, validRange } from "./model";

const NOW = Date.UTC(2026, 10, 19, 12, 0, 0);
const pot = (id: string, over: Partial<Pot> = {}): Pot => ({
  id, name: null, plant: "Tomato", plantRanges: BUILTIN.Tomato.ranges, ranges: {}, archived: false, ts: new Date(NOW - 10_000), readings: { soil_moisture_pct: 60 }, state: "online", ...over,
});
const [SOIL, TEMP] = [METRICS[0], METRICS[1]];

describe("isLive and valueOf", () => {
  it("trusts readings only from an online, recent node", () => {
    expect(isLive(pot("a"), NOW)).toBe(true);
    expect(isLive(pot("a", { state: "offline" }), NOW)).toBe(false);
    expect(isLive(pot("a", { ts: new Date(NOW - STALE_MS - 1) }), NOW)).toBe(false);
    expect(isLive(pot("a", { ts: null }), NOW)).toBe(false);
  });
  it("hides the value of a node that is not live", () => {
    expect(valueOf(pot("a"), SOIL, NOW)).toBe(60);
    expect(valueOf(pot("a", { state: "offline" }), SOIL, NOW)).toBeNull();
    expect(valueOf(pot("a"), TEMP, NOW)).toBeNull(); // sensor not installed
  });
});

describe("ranges and levels", () => {
  it("uses the plant default unless the pot overrides it", () => {
    expect(rangeOf(pot("a"), "soil")).toEqual([55, 75]);
    expect(rangeOf(pot("a", { ranges: { soil: [30, 40] } }), "soil")).toEqual([30, 40]);
  });
  it("judges a reading against the pot's own range", () => {
    expect(badCount(pot("a"), NOW)).toBe(0); // 60 is inside Tomato's 55-75
    expect(badCount(pot("a", { ranges: { soil: [70, 90] } }), NOW)).toBe(1);
    expect(badCount(pot("a", { state: "offline" }), NOW)).toBe(0);
  });
  it("classifies low, ok and high", () => {
    expect(level([55, 75], 54.9)).toBe("low");
    expect(level([55, 75], 55)).toBe("ok");
    expect(level([55, 75], 75)).toBe("ok");
    expect(level([55, 75], 75.1)).toBe("high");
    expect(level([55, 75], null)).toBeNull();
  });
  it("accepts only sensible custom ranges", () => {
    expect(validRange(SOIL, 40, 60)).toBe(true);
    expect(validRange(SOIL, 60, 40)).toBe(false);
    expect(validRange(SOIL, 50, 50)).toBe(false);
    expect(validRange(SOIL, -1, 50)).toBe(false);
    expect(validRange(SOIL, 10, 101)).toBe(false);
    expect(validRange(SOIL, NaN, 50)).toBe(false);
  });
});

describe("pot order", () => {
  const pots = [pot("c"), pot("a"), pot("b")];
  it("follows the saved layout, then new nodes by id", () => {
    expect(orderPots(pots, ["b", "c"]).map((p) => p.id)).toEqual(["b", "c", "a"]);
  });
  it("ignores layout entries for nodes that no longer exist", () => {
    expect(orderPots(pots, ["x", "c", "y"]).map((p) => p.id)).toEqual(["c", "a", "b"]);
  });
  it("moves a pot before the one it is dropped on", () => {
    expect(moveBefore(["a", "b", "c"], "c", "a")).toEqual(["c", "a", "b"]);
    expect(moveBefore(["a", "b", "c"], "a", "c")).toEqual(["b", "c", "a"]); // dragged forward: lands after it
  });
  it("returns the same array when nothing moves", () => {
    const o = ["a", "b"];
    expect(moveBefore(o, "a", "a")).toBe(o);
    expect(moveBy(o, "a", -1)).toBe(o);
    expect(moveBy(o, "b", 1)).toBe(o);
  });
  it("moves one step", () => {
    expect(moveBy(["a", "b", "c"], "b", 1)).toEqual(["a", "c", "b"]);
    expect(moveBy(["a", "b", "c"], "b", -1)).toEqual(["b", "a", "c"]);
  });
});

describe("isLeftover", () => {
  it("is only a pot with an offline status and nothing else", () => {
    expect(isLeftover({ status: { state: "offline" } })).toBe(true);
    expect(isLeftover({ status: { state: "online" } })).toBe(false);
    expect(isLeftover({ status: { state: "offline" }, latest: {} })).toBe(false);
    expect(isLeftover({ status: { state: "offline" }, config: {} })).toBe(false);
  });
});
