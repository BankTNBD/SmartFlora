import { describe, expect, it } from "vitest";
import { BUILTIN, buildCatalog, modelFor, plantName, rangesFor, toPlantTypeDoc } from "./plants";

const valid = {
  name: { th: "สะระแหน่", en: "Mint" },
  ranges: { soil: [40, 60], temp: [10, 35], hum: [50, 80], lux: [5000, 20000] },
  model: { shape: "herb", leaf: "#2e7d32", fruit: "#2e7d32" },
};
const tr = (id: string) => "built-in " + id;

describe("toPlantTypeDoc", () => {
  it("reads a valid document", () => {
    expect(toPlantTypeDoc("mint", valid)).toMatchObject({ id: "mint", name: { th: "สะระแหน่", en: "Mint" }, model: { shape: "herb" } });
  });
  it("accepts a name in one language only", () => {
    expect(toPlantTypeDoc("mint", { ...valid, name: { th: "สะระแหน่" } })?.name).toEqual({ th: "สะระแหน่", en: "" });
  });
  it("rejects a missing or out-of-limit range", () => {
    expect(toPlantTypeDoc("m", { ...valid, ranges: { ...valid.ranges, lux: undefined } })).toBeNull();
    expect(toPlantTypeDoc("m", { ...valid, ranges: { ...valid.ranges, soil: [60, 40] } })).toBeNull();
    expect(toPlantTypeDoc("m", { ...valid, ranges: { ...valid.ranges, soil: [0, 101] } })).toBeNull();
  });
  it("rejects an unknown shape or a bad colour", () => {
    expect(toPlantTypeDoc("m", { ...valid, model: { ...valid.model, shape: "tree" } })).toBeNull();
    expect(toPlantTypeDoc("m", { ...valid, model: { ...valid.model, leaf: "green" } })).toBeNull();
    expect(toPlantTypeDoc("m", null)).toBeNull();
  });
});

describe("catalog", () => {
  const mint = toPlantTypeDoc("mint", valid)!;
  it("starts with the four built-ins, then custom types", () => {
    expect(buildCatalog([mint]).map((t) => t.id)).toEqual(["Tomato", "Basil", "Lettuce", "Chili pepper", "mint"]);
    expect(buildCatalog([]).every((t) => t.builtin && !t.saved)).toBe(true);
  });
  it("lets a saved document change a built-in type", () => {
    const changed = toPlantTypeDoc("Tomato", { ...valid, ranges: { ...valid.ranges, soil: [30, 40] } })!;
    const tomato = buildCatalog([changed])[0];
    expect(tomato).toMatchObject({ id: "Tomato", builtin: true, saved: true });
    expect(tomato.ranges.soil).toEqual([30, 40]);
    expect(buildCatalog([changed]).filter((t) => t.id === "Tomato")).toHaveLength(1);
  });
  it("finds ranges and model, falling back to Tomato for a deleted type", () => {
    const cat = buildCatalog([mint]);
    expect(rangesFor(cat, "mint").soil).toEqual([40, 60]);
    expect(rangesFor(cat, "gone")).toEqual(BUILTIN.Tomato.ranges);
    expect(rangesFor(cat, "Basil")).toEqual(BUILTIN.Basil.ranges);
    expect(modelFor(cat, "gone")).toEqual(BUILTIN.Tomato.model);
  });
  it("names a type in the chosen language, then the other one, then the built-in name or id", () => {
    const cat = buildCatalog([mint, toPlantTypeDoc("herb2", { ...valid, name: { en: "Parsley" } })!]);
    expect(plantName(cat, "mint", "th", tr)).toBe("สะระแหน่");
    expect(plantName(cat, "mint", "en", tr)).toBe("Mint");
    expect(plantName(cat, "herb2", "th", tr)).toBe("Parsley");
    expect(plantName(cat, "Basil", "th", tr)).toBe("built-in Basil");
    expect(plantName(cat, "gone", "th", tr)).toBe("gone");
  });
});
