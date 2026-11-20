// Plants, metrics and status levels. Default optimal ranges are from docs/design/DESIGN.md §4.1; each pot can
// override them (see Pot.ranges).
export const SPECIES = {
  Tomato: { soil: [55, 75], temp: [20, 30], hum: [55, 75], lux: [15000, 40000] },
  Basil: { soil: [50, 70], temp: [18, 28], hum: [40, 65], lux: [10000, 30000] },
  Lettuce: { soil: [60, 80], temp: [15, 22], hum: [50, 70], lux: [8000, 20000] },
  "Chili pepper": { soil: [45, 65], temp: [22, 32], hum: [50, 70], lux: [15000, 40000] },
} as const;
export type Species = keyof typeof SPECIES;
export const SPECIES_LIST = Object.keys(SPECIES) as Species[];
export const DEFAULT_SPECIES: Species = "Tomato";
export const toSpecies = (s: unknown): Species => (typeof s === "string" && s in SPECIES ? (s as Species) : DEFAULT_SPECIES);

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

/** The pot's own range if it set one, otherwise the plant's default. */
export const rangeOf = (plant: Species, ranges: Ranges, k: MetricKey): Range => ranges[k] ?? SPECIES[plant][k];

/** A usable range: finite, min below max, inside the sensor's limits. */
export const validRange = (m: Metric, lo: number, hi: number) => Number.isFinite(lo) && Number.isFinite(hi) && lo < hi && lo >= m.min && hi <= m.max;

export type Level = "low" | "high" | "ok";
export const level = (range: Range, v: number | null): Level | null => (v === null ? null : v < range[0] ? "low" : v > range[1] ? "high" : "ok");

// A node samples every 5 s but the gateway uploads about every 30 s; beyond this the data is stale.
export const STALE_MS = 120_000;
