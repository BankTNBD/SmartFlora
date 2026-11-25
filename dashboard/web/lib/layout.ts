// Where pots stand on a greenhouse floor (docs/design/DESIGN.md §8). Positions are [x, z] in the greenhouse's own
// units, with (0, 0) at the middle of the 5.6 x 5.6 floor. A pot without a saved position stands in the automatic grid.

export type Pos = readonly [number, number];

export const FLOOR = 5.6;
const WALL_MARGIN = 0.12; // between a pot's rim and the glass
const POT_RADIUS = 0.56; // at scale 1

/** Pots shrink once there are more than four, so they all fit. */
export const scaleFor = (n: number) => (n <= 4 ? 1 : 0.8);

/** The automatic grid slot of pot `i` out of `n`: two columns up to four pots, then three. */
export function gridSlot(i: number, n: number): Pos {
  const cols = n <= 4 ? Math.min(2, Math.max(1, n)) : 3, rows = Math.ceil(n / cols);
  const gap = cols === 2 ? 1.6 : 1.35;
  return [((i % cols) - (cols - 1) / 2) * gap, (Math.floor(i / cols) - (rows - 1) / 2) * gap];
}

/** Keeps a pot of scale `k` inside the walls. */
export function clampPos([x, z]: Pos, k: number): Pos {
  const lim = FLOOR / 2 - POT_RADIUS * k - WALL_MARGIN;
  return [Math.min(lim, Math.max(-lim, x)), Math.min(lim, Math.max(-lim, z))];
}

/** True when a pot of scale `k` at `pos` would touch one of `others`. */
export function overlaps(pos: Pos, others: readonly Pos[], k: number): boolean {
  const min = 2 * POT_RADIUS * k;
  return others.some((o) => Math.hypot(o[0] - pos[0], o[1] - pos[1]) < min);
}

/** A saved position from Firestore, or null when it is not a usable [x, z]. */
export function toPos(v: unknown): Pos | null {
  if (!Array.isArray(v) || v.length !== 2 || typeof v[0] !== "number" || typeof v[1] !== "number") return null;
  if (!Number.isFinite(v[0]) || !Number.isFinite(v[1])) return null;
  return clampPos([v[0], v[1]], 1);
}
