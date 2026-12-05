import { describe, expect, it } from "vitest";
import { nearest, summarize } from "./history";

const T = Date.UTC(2026, 11, 5, 3, 0, 0);

describe("chart numbers", () => {
  const points = [0, 10, 20, 30].map((s, i) => ({ ts: new Date(T + s * 1000), v: [50, 60, 70, 80][i] }));
  it("summarizes a series against its range", () => {
    expect(summarize(points, [55, 75])).toEqual({ min: 50, max: 80, avg: 65, inRange: 50 });
    expect(summarize(points)?.inRange).toBeNull();
    expect(summarize([])).toBeNull();
  });
  it("finds the sample nearest a time", () => {
    expect([T - 5_000, T + 4_000, T + 6_000, T + 25_001, T + 99_000].map((t) => nearest(points, t))).toEqual([0, 0, 1, 3, 3]);
    expect(nearest(points.slice(0, 1), T + 5)).toBe(0);
  });
});
