// Pure logic for pots (one pot = one sensor node) and their order in a greenhouse (one gateway).
import { level, METRICS, rangeOf, type FullRanges, type Level, type Metric, type Ranges, STALE_MS } from "./model";

export type Readings = Record<string, number | null>;

export interface Pot {
  id: string; // node_id
  name: string | null; // config.name
  plant: string; // config.plant: the id of a plant type (see plants.ts)
  plantRanges: FullRanges; // that plant type's ranges, filled in from the catalog
  ranges: Ranges; // config.ranges: per-metric overrides of the plant's defaults
  archived: boolean; // config.archived: hidden from the dashboard (a node that was removed or was only a test)
  ts: Date | null; // when `readings` were taken
  readings: Readings | null;
  state: "online" | "offline" | null;
}

/** Online and reported recently: only then are its readings trusted. */
export const isLive = (p: Pot, now: number) => p.state !== "offline" && !!p.ts && now - p.ts.getTime() < STALE_MS;

export const valueOf = (p: Pot, m: Metric, now: number): number | null => (isLive(p, now) ? (p.readings?.[m.field] ?? null) : null);

export const levelOf = (p: Pot, m: Metric, now: number): Level | null => level(rangeOf(p, m.k), valueOf(p, m, now));

/** Number of metrics currently out of range. */
export const badCount = (p: Pot, now: number) =>
  METRICS.filter((m) => {
    const l = levelOf(p, m, now);
    return l !== null && l !== "ok";
  }).length;

/** Pots in the order saved in the greenhouse's `layout`; pots not in it (new nodes) follow, sorted by id. */
export function orderPots(pots: Pot[], layout: string[]): Pot[] {
  const byId = new Map(pots.map((p) => [p.id, p]));
  const placed = layout.flatMap((id) => (byId.has(id) ? [byId.get(id)!] : []));
  const seen = new Set(placed.map((p) => p.id));
  return [...placed, ...pots.filter((p) => !seen.has(p.id)).sort((a, b) => a.id.localeCompare(b.id))];
}

/** Move `from` to where `to` is. Returns the same array when nothing changes. */
export function moveBefore(order: string[], from: string, to: string): string[] {
  const i = order.indexOf(from), j = order.indexOf(to);
  if (i < 0 || j < 0 || i === j) return order;
  const next = order.filter((id) => id !== from);
  next.splice(next.indexOf(to) + (i < j ? 1 : 0), 0, from);
  return next;
}

/** Move one step left (-1) or right (+1). */
export function moveBy(order: string[], id: string, step: -1 | 1): string[] {
  const i = order.indexOf(id), j = i + step;
  if (i < 0 || j < 0 || j >= order.length) return order;
  const next = [...order];
  [next[i], next[j]] = [next[j], next[i]];
  return next;
}

/** What is left of a deleted pot when its node's last "offline" is delivered again: a status and nothing else. */
export const isLeftover = (d: { latest?: unknown; config?: unknown; status?: { state?: unknown } }) =>
  !d.latest && !d.config && d.status?.state === "offline";
