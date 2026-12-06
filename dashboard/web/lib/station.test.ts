import { describe, expect, it } from "vitest";
import { STALE_MS } from "./model";
import { stationOnline, toCommand, toControl, toTank } from "./station";

const NOW = Date.UTC(2026, 10, 25, 3, 0, 0);
const at = (ms: number) => ({ toDate: () => new Date(ms) });

describe("tank", () => {
  it("reads the latest sample and its faults", () => {
    const tank = toTank({ ts: at(NOW), readings: { water_level_pct: 72.5, water_distance_cm: null, water_tds_ppm: 410 }, faults: [{ sensor: "ultrasonic", code: "no_response" }, { bad: 1 }] });
    expect(tank).toMatchObject({ level: 72.5, distance: null, tds: 410, faults: [{ sensor: "ultrasonic", code: "no_response" }] });
  });
  it("is null without a time or readings", () => {
    expect(toTank(undefined)).toBeNull();
    expect(toTank({ readings: {} })).toBeNull();
    expect(toTank({ ts: at(NOW) })).toBeNull();
  });
});

describe("control state", () => {
  it("reads mode, relays and why the pump is off", () => {
    expect(toControl({ ts: at(NOW), mode: "auto", pump: "off", fan: "on", pump_reason: "low_water" })).toMatchObject({ mode: "auto", pump: false, fan: true, pumpReason: "low_water", aiAdvice: null });
  });
  it("reads active AI advice in auto mode and ignores it otherwise", () => {
    const c = toControl({
      ts: at(NOW), mode: "auto", pump: "on", fan: "off",
      ai_advice: { watering: "more", ventilation: "less", watering_confidence: 0.85, ventilation_confidence: 0.72, model: "gemini-decision-1", at: "2026-12-06T05:00:00.000Z" },
    });
    expect(c?.aiAdvice).toMatchObject({
      watering: "more", ventilation: "less", wateringConfidence: 0.85, ventilationConfidence: 0.72, model: "gemini-decision-1",
    });
    expect(c?.aiAdvice?.at?.toISOString()).toBe("2026-12-06T05:00:00.000Z");
    expect(toControl({ ts: at(NOW), mode: "manual", pump: "off", fan: "off", ai_advice: { watering: "more", ventilation: "same" } })?.aiAdvice).toBeNull();
    expect(toControl({ ts: at(NOW), mode: "auto", pump: "off", fan: "off", ai_advice: { watering: "lots", ventilation: "same" } })?.aiAdvice).toBeNull();
  });
  it("rejects an unknown mode and ignores an unknown reason", () => {
    expect(toControl({ ts: at(NOW), mode: "turbo", pump: "on", fan: "on" })).toBeNull();
    expect(toControl({ ts: at(NOW), mode: "manual", pump: "on", fan: "off", pump_reason: "??" })?.pumpReason).toBeNull();
    expect(toControl({ ts: at(NOW), mode: "auto", pump: "off", fan: "off", pump_reason: "emergency_stop" })?.pumpReason).toBe("emergency_stop");
  });
});

describe("commands", () => {
  it("is waiting until the gateway answers", () => {
    expect(toCommand("a", { actuator: "pump", state: "on" })?.result).toBeNull();
    expect(toCommand("a", { actuator: "pump", state: "on", result: { status: "rejected", error_code: "low_water" } })?.result).toEqual({ status: "rejected", error: "low_water" });
    expect(toCommand("a", { actuator: "heater", state: "on" })).toBeNull();
  });
});

describe("station online", () => {
  const control = toControl({ ts: at(NOW - STALE_MS - 1), mode: "manual", pump: "off", fan: "off" });
  it("needs a recent tank sample or control state", () => {
    expect(stationOnline(null, control, NOW)).toBe(false);
    expect(stationOnline(toTank({ ts: at(NOW - 20_000), readings: {} }), control, NOW)).toBe(true);
    expect(stationOnline(null, null, NOW)).toBe(false);
  });
});
