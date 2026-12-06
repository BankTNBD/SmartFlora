// Pure parsing and sums over what happened: the pump and fan's past states, the gateway's alerts, and the numbers under
// a history chart. The Firestore reads are in farm.ts.
import type { Range } from "./model";
import type { Actuator, Control } from "./station";
import { ACTUATORS } from "./station";

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw | null => (v && typeof v === "object" ? (v as Raw) : null);
const date = (v: unknown): Date | null => (typeof (v as { toDate?: unknown } | null)?.toDate === "function" ? (v as { toDate: () => Date }).toDate() : null);

export interface Run {
  from: number; // epoch ms
  to: number;
}

/** When actuator `a` was on between `from` and `to`, from the control states (oldest first). A run still going counts even
 * if it began at `to`. */
export function runsOf(states: Control[], a: Actuator, from: number, to: number): Run[] {
  const runs: Run[] = [];
  let start: number | null = null;
  const close = (end: number, going = false) => {
    if (start === null) return;
    const run = { from: Math.max(start, from), to: Math.min(end, to) };
    if (run.to > run.from || (going && run.to === run.from)) runs.push(run);
    start = null;
  };
  for (const s of states) {
    if (s[a]) start ??= s.ts.getTime();
    else close(s.ts.getTime());
  }
  close(to, true);
  return runs;
}

/** When `a` took its present position; null when the history does not go back that far. */
export function sinceOf(states: Control[], a: Actuator): Date | null {
  let i = states.length - 1;
  if (i < 0) return null;
  while (i > 0 && states[i - 1][a] === states[i][a]) i--;
  return i === 0 ? null : states[i].ts;
}

export interface Change {
  ts: Date;
  actuator: Actuator;
  on: boolean;
  mode: Control["mode"];
  reason: Control["pumpReason"]; // why the gateway forced the pump off
}

/** Every time the pump or fan switched, newest first. */
export function changesOf(states: Control[]): Change[] {
  const out: Change[] = [];
  for (let i = 1; i < states.length; i++) {
    const s = states[i];
    for (const a of ACTUATORS) {
      if (s[a] !== states[i - 1][a]) out.push({ ts: s.ts, actuator: a, on: s[a], mode: s.mode, reason: a === "pump" && !s[a] ? s.pumpReason : null });
    }
  }
  return out.reverse();
}

/** A duration as parts for the dictionary: dur_s {s}, dur_m {m} {s}, dur_h {h} {m}. */
export function durationParts(ms: number): { key: "dur_s" | "dur_m" | "dur_h"; params: Record<string, number> } {
  const total = Math.max(0, Math.round(ms / 1000));
  if (total < 60) return { key: "dur_s", params: { s: total } };
  if (total < 3600) return { key: "dur_m", params: { m: Math.floor(total / 60), s: total % 60 } };
  return { key: "dur_h", params: { h: Math.floor(total / 3600), m: Math.floor((total % 3600) / 60) } };
}

export const ALERT_KINDS = ["pot_offline", "pot_low", "pot_high", "pot_sensor", "water_low", "tds_low", "tds_high", "tank_sensor", "pump_max_runtime", "gateway_started", "ai_advice", "emergency_stop"] as const;
export type AlertKind = (typeof ALERT_KINDS)[number];
export type Advice = "less" | "same" | "more";
/** The AI's advice on watering or ventilation; `confidence` (0..1) is null when the advice just ran out. */
export interface Advised {
  advice: Advice;
  confidence: number | null;
}

/** One event the gateway reported (contracts/gateway-cloud/uplink-frame `alert`). */
export interface AlertEntry {
  id: string;
  ts: Date;
  kind: AlertKind;
  raised: boolean; // false: the problem ended
  nodeId: string | null;
  metric: "soil" | "temp" | "hum" | null;
  sensor: string | null;
  value: number | null;
  limit: number | null;
  watering: Advised | null; // both set for ai_advice only
  ventilation: Advised | null;
}

export function toAlert(id: string, raw: unknown): AlertEntry | null {
  const d = obj(raw), ts = date(d?.ts);
  if (!d || !ts || !ALERT_KINDS.includes(d.kind as AlertKind) || (d.state !== "raised" && d.state !== "cleared")) return null;
  const kind = d.kind as AlertKind;
  const metric = d.metric === "soil" || d.metric === "temp" || d.metric === "hum" ? d.metric : null;
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const text = (v: unknown) => (typeof v === "string" ? v : null);
  // A kind that names a pot, metric or sensor is unreadable without it.
  if (kind.startsWith("pot_") && !text(d.node_id)) return null;
  if ((kind === "pot_low" || kind === "pot_high") && !metric) return null;
  if (kind.endsWith("_sensor") && !text(d.sensor)) return null;
  const advised = (v: unknown, sure: unknown): Advised | null => (v === "less" || v === "same" || v === "more" ? { advice: v, confidence: num(sure) } : null);
  const watering = kind === "ai_advice" ? advised(d.watering, d.watering_confidence) : null;
  const ventilation = kind === "ai_advice" ? advised(d.ventilation, d.ventilation_confidence) : null;
  if (kind === "ai_advice" && (!watering || !ventilation)) return null;
  return { id, ts, kind, raised: d.state === "raised", nodeId: text(d.node_id), metric, sensor: text(d.sensor), value: num(d.value), limit: num(d.limit), watering, ventilation };
}

export const alertKey = (a: AlertEntry) => `ev_${a.kind}${a.raised ? "" : "_end"}`;

export type AlertStatus = "ok" | "warn" | "bad" | "off";
export const alertStatus = (a: AlertEntry): AlertStatus =>
  !a.raised ? "ok" : a.kind === "gateway_started" || a.kind === "ai_advice" ? "off" : a.kind === "pot_low" || a.kind === "pot_high" || a.kind === "tds_low" || a.kind === "tds_high" || a.kind === "pump_max_runtime" ? "warn" : "bad";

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
