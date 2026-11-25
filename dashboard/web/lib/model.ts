// Metrics and status levels. The plants' default optimal ranges live in plants.ts; each pot can override them (see Pot.ranges).
// min/max are the sensor limits from contracts/common/common.schema.json (also enforced by the Firestore rules).
export const METRICS = [
  { k: "soil", field: "soil_moisture_pct", unit: "%", min: 0, max: 100 },
  { k: "temp", field: "air_temp_c", unit: "°C", min: -40, max: 80 },
  { k: "hum", field: "air_humidity_pct", unit: "%", min: 0, max: 100 },
  { k: "lux", field: "light_lux", unit: "lx", min: 0, max: 131068 },
] as const;
export type Metric = (typeof METRICS)[number];
export type MetricKey = Metric["k"];

export type Range = readonly [number, number];
export type Ranges = Partial<Record<MetricKey, Range>>;
/** A plant type's ranges: every metric has one. */
export type FullRanges = Record<MetricKey, Range>;

/** The pot's own range if it set one, otherwise its plant type's. */
export const rangeOf = (p: { plantRanges: FullRanges; ranges: Ranges }, k: MetricKey): Range => p.ranges[k] ?? p.plantRanges[k];

/** A usable range: finite, min below max, inside the sensor's limits. */
export const validRange = (m: Metric, lo: number, hi: number) => Number.isFinite(lo) && Number.isFinite(hi) && lo < hi && lo >= m.min && hi <= m.max;

export type Level = "low" | "high" | "ok";
export const level = (range: Range, v: number | null): Level | null => (v === null ? null : v < range[0] ? "low" : v > range[1] ? "high" : "ok");

// A node samples every 5 s but the gateway uploads about every 30 s; beyond this the data is stale.
export const STALE_MS = 120_000;

/** The 3D scene draws at most this many pots per greenhouse. */
export const MAX_SCENE_POTS = 9;
