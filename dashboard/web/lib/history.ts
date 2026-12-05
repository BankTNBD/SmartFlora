// Pure sums for the numbers under a history chart and the sample being pointed at.
import type { Range } from "./model";

export interface Point {
  ts: Date;
  v: number;
}

/** The numbers under a chart. `inRange` is the share of samples inside the optimal range, in percent. */
export function summarize(points: Point[], range?: Range) {
  if (points.length === 0) return null;
  let min = Infinity, max = -Infinity, sum = 0, inside = 0;
  for (const { v } of points) {
    min = Math.min(min, v);
    max = Math.max(max, v);
    sum += v;
    if (range && v >= range[0] && v <= range[1]) inside++;
  }
  return { min, max, avg: sum / points.length, inRange: range ? Math.round((inside / points.length) * 100) : null };
}

/** The index of the point closest in time to `t`; points are oldest first and not empty. */
export function nearest(points: Point[], t: number): number {
  let lo = 0, hi = points.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (points[mid].ts.getTime() <= t) lo = mid;
    else hi = mid;
  }
  return t - points[lo].ts.getTime() <= points[hi].ts.getTime() - t ? lo : hi;
}
