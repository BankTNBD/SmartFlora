// The greenhouse station wired to the gateway: the water tank sensors and the pump and fan relays (see gateway/README.md).
// Pure parsing and rules; the Firestore reads are in farm.ts and the writes in actions.ts.
import { STALE_MS } from "./model";

/** The dashboard warns below this level. The gateway has its own cut-off for the pump (min_water_level_pct). */
export const LOW_WATER_PCT = 20;
/** How long a switch command stays valid, in seconds (the rules allow at most 60). */
export const COMMAND_TTL_S = 15;

export const ACTUATORS = ["pump", "fan"] as const;
export type Actuator = (typeof ACTUATORS)[number];
export type Mode = "auto" | "manual";
export const isMode = (v: unknown): v is Mode => v === "auto" || v === "manual";

export interface Fault {
  sensor: string; // "ultrasonic" | "tds"
  code: string; // "no_response" | "out_of_range" | "disconnected"
}

/** The tank's latest sample. A null value means the sensor failed (see faults) or is not installed. */
export interface Tank {
  ts: Date;
  level: number | null; // %
  distance: number | null; // cm, sensor to water
  tds: number | null; // ppm
  faults: Fault[];
}

const PUMP_REASONS = ["low_water", "max_runtime", "emergency_stop"] as const; // emergency_stop: the fan is off too
export type PumpReason = (typeof PUMP_REASONS)[number];

export const ADVICE_VALUES = ["less", "same", "more"] as const;
export type Advice = (typeof ADVICE_VALUES)[number];
export const isAdvice = (v: unknown): v is Advice => ADVICE_VALUES.includes(v as Advice);

/** Active AI advice reported by the gateway in auto mode (gateway/ai.py). */
export interface AiAdvice {
  watering: Advice;
  ventilation: Advice;
  wateringConfidence: number | null;
  ventilationConfidence: number | null;
  model: string | null;
  at: Date | null;
}

/** What the gateway says the relays are doing. */
export interface Control {
  ts: Date;
  mode: Mode;
  pump: boolean;
  fan: boolean;
  pumpReason: PumpReason | null; // why the pump was forced off or refused
  aiAdvice?: AiAdvice | null; // in auto mode: active advice shifting the switching points
}

export interface Command {
  id: string;
  actuator: Actuator;
  state: "on" | "off";
  result: { status: "applied" | "rejected"; error: string | null } | null; // null until the gateway answers
}

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw | null => (v && typeof v === "object" ? (v as Raw) : null);
// Firestore Timestamps, without importing firebase here
const date = (v: unknown): Date | null => (typeof (v as { toDate?: unknown } | null)?.toDate === "function" ? (v as { toDate: () => Date }).toDate() : null);
const isoDate = (v: unknown): Date | null => {
  if (typeof v !== "string") return null;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? null : d;
};
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const conf = (v: unknown): number | null => {
  const n = num(v);
  return n !== null && n >= 0 && n <= 1 ? n : null;
};

function toAiAdvice(raw: unknown): AiAdvice | null {
  const a = obj(raw);
  if (!a || !isAdvice(a.watering) || !isAdvice(a.ventilation)) return null;
  return {
    watering: a.watering,
    ventilation: a.ventilation,
    wateringConfidence: conf(a.watering_confidence),
    ventilationConfidence: conf(a.ventilation_confidence),
    model: typeof a.model === "string" && a.model ? a.model : null,
    at: date(a.at) ?? isoDate(a.at),
  };
}

export function toTank(raw: unknown): Tank | null {
  const d = obj(raw), ts = date(d?.ts), r = obj(d?.readings);
  if (!d || !ts || !r) return null;
  const faults = Array.isArray(d.faults) ? d.faults.flatMap((f) => (typeof f?.sensor === "string" && typeof f?.code === "string" ? [{ sensor: f.sensor, code: f.code }] : [])) : [];
  return { ts, level: num(r.water_level_pct), distance: num(r.water_distance_cm), tds: num(r.water_tds_ppm), faults };
}

export function toControl(raw: unknown): Control | null {
  const d = obj(raw), ts = date(d?.ts);
  if (!d || !ts || !isMode(d.mode)) return null;
  const reason = PUMP_REASONS.find((r) => r === d.pump_reason) ?? null;
  const aiAdvice = d.mode === "auto" ? toAiAdvice(d.ai_advice) : null;
  return { ts, mode: d.mode, pump: d.pump === "on", fan: d.fan === "on", pumpReason: reason, aiAdvice };
}

export function toCommand(id: string, raw: unknown): Command | null {
  const d = obj(raw);
  if (!d || !ACTUATORS.includes(d.actuator as Actuator) || (d.state !== "on" && d.state !== "off")) return null;
  const r = obj(d.result);
  const status = r?.status === "applied" || r?.status === "rejected" ? r.status : null;
  return { id, actuator: d.actuator as Actuator, state: d.state, result: status ? { status, error: typeof r?.error_code === "string" ? r.error_code : null } : null };
}

/** The station reported recently (the tank is uploaded about every 30 s), so its state can be trusted. */
export const stationOnline = (tank: Tank | null, control: Control | null, now: number) =>
  [tank?.ts, control?.ts].some((ts) => !!ts && now - ts.getTime() < STALE_MS);
