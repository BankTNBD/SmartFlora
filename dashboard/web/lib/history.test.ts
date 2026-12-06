import { describe, expect, it } from "vitest";
import { alertKey, alertStatus, changesOf, durationParts, nearest, runsOf, sinceOf, summarize, toAlert, ALERT_KINDS } from "./history";
import { I18N } from "./i18n";
import { toControl, type Control } from "./station";

const T = Date.UTC(2026, 11, 5, 3, 0, 0);
const at = (s: number) => ({ toDate: () => new Date(T + s * 1000) });
const state = (s: number, pump: "on" | "off", fan: "on" | "off" = "off", extra: object = {}) => toControl({ ts: at(s), mode: "manual", pump, fan, ...extra }) as Control;
const states = [state(0, "off"), state(10, "on"), state(20, "on", "on"), state(70, "off", "on", { pump_reason: "max_runtime" }), state(200, "on", "on")];
const secs = (r: { from: number; to: number }[]) => r.map((x) => [(x.from - T) / 1000, (x.to - T) / 1000]);

describe("actuator history", () => {
  it("finds when each was on, cut to the window", () => {
    expect(secs(runsOf(states, "pump", T, T + 300_000))).toEqual([[10, 70], [200, 300]]);
    expect(secs(runsOf(states, "pump", T + 50_000, T + 60_000))).toEqual([[50, 60]]);
    expect(secs(runsOf(states, "fan", T + 100_000, T + 300_000))).toEqual([[100, 300]]); // switched on before the window
    expect(runsOf([], "pump", T, T + 1)).toEqual([]);
    expect(secs(runsOf(states, "pump", T, T + 200_000))).toEqual([[10, 70], [200, 200]]); // just switched on
  });
  it("tells since when, if the history shows the switch", () => {
    expect(sinceOf(states, "pump")?.getTime()).toBe(T + 200_000);
    expect(sinceOf(states, "fan")?.getTime()).toBe(T + 20_000);
    expect(sinceOf(states.slice(0, 1), "pump")).toBeNull();
    expect(sinceOf([], "pump")).toBeNull();
  });
  it("lists the switches, newest first, with why the pump was stopped", () => {
    expect(changesOf(states).map((c) => [(c.ts.getTime() - T) / 1000, c.actuator, c.on, c.reason])).toEqual([
      [200, "pump", true, null], [70, "pump", false, "max_runtime"], [20, "fan", true, null], [10, "pump", true, null],
    ]);
  });
  it("splits a duration", () => {
    expect(durationParts(9_400)).toEqual({ key: "dur_s", params: { s: 9 } });
    expect(durationParts(125_000)).toEqual({ key: "dur_m", params: { m: 2, s: 5 } });
    expect(durationParts(7_500_000)).toEqual({ key: "dur_h", params: { h: 2, m: 5 } });
  });
});

describe("alerts", () => {
  const raw = { ts: at(0), kind: "pot_low", state: "raised", node_id: "node-a", metric: "soil", value: 40, limit: 55 };
  it("reads an event and picks its words and colour", () => {
    const a = toAlert("1", raw)!;
    expect(a).toMatchObject({ raised: true, nodeId: "node-a", metric: "soil", value: 40, limit: 55 });
    expect([alertKey(a), alertStatus(a)]).toEqual(["ev_pot_low", "warn"]);
    const end = toAlert("2", { ...raw, state: "cleared" })!;
    expect([alertKey(end), alertStatus(end)]).toEqual(["ev_pot_low_end", "ok"]);
  });
  it("reads the AI's advice", () => {
    const advice = { ts: at(0), kind: "ai_advice", state: "raised", watering: "more", ventilation: "same", watering_confidence: 0.82 };
    const a = toAlert("1", advice)!;
    expect(a).toMatchObject({ watering: { advice: "more", confidence: 0.82 }, ventilation: { advice: "same", confidence: null } });
    expect([alertKey(a), alertStatus(a)]).toEqual(["ev_ai_advice", "off"]);
    expect(toAlert("2", { ...advice, ventilation: "lots" })).toBeNull();
  });
  it("reads the emergency stop", () => {
    const a = toAlert("1", { ts: at(0), kind: "emergency_stop", state: "raised" })!;
    expect([alertKey(a), alertStatus(a)]).toEqual(["ev_emergency_stop", "bad"]);
  });
  it("skips what it cannot read", () => {
    for (const bad of [{ ...raw, kind: "fire" }, { ...raw, state: "?" }, { ...raw, node_id: undefined }, { ...raw, metric: "co2" }, { ts: at(0), kind: "tank_sensor", state: "raised" }])
      expect(toAlert("x", bad)).toBeNull();
  });
  it("has words in both languages for every kind", () => {
    for (const lang of ["th", "en"] as const) {
      const dict = I18N[lang] as Record<string, string>;
      for (const kind of ALERT_KINDS) {
        expect(dict[`ev_${kind}`], kind).toBeTruthy();
        if (kind !== "gateway_started" && kind !== "pump_max_runtime") expect(dict[`ev_${kind}_end`], kind).toBeTruthy();
      }
    }
  });
});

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
