// Plant types: the name, the look of the 3D model and the optimal ranges of each kind of plant.
// Four types are built in (docs/design/DESIGN.md §4.1). Users can change them or add their own on the /plants page;
// those are stored in Firestore as plant_types/{id} and layered over the built-ins by buildCatalog.
import { METRICS, validRange, type FullRanges, type MetricKey } from "./model";

/** How the 3D plant is built. */
export const SHAPES = ["fruiting", "pod", "herb", "rosette"] as const;
export type Shape = (typeof SHAPES)[number];
/** Shapes that carry fruit, so the fruit colour matters. */
export const HAS_FRUIT: readonly Shape[] = ["fruiting", "pod"];

export interface PlantModel {
  shape: Shape;
  leaf: string; // #rrggbb
  fruit: string; // #rrggbb, only drawn for shapes in HAS_FRUIT
}

export interface Name {
  th: string;
  en: string;
}

/** What is stored in Firestore for a plant type. A name may be empty in one language. */
export interface PlantTypeDoc {
  id: string;
  name: Name;
  ranges: FullRanges;
  model: PlantModel;
}

/** A plant type as the dashboard uses it. */
export interface PlantType extends PlantTypeDoc {
  builtin: boolean; // one of the four that ship with the dashboard
  saved: boolean; // has a document in Firestore: a custom type, or a built-in that was changed
}

export const MAX_NAME = 24;
export const DEFAULT_SPECIES = "Tomato";

// Default optimal ranges from docs/design/DESIGN.md §4.1.
export const BUILTIN: Record<string, { ranges: FullRanges; model: PlantModel }> = {
  Tomato: {
    ranges: { soil: [55, 75], temp: [20, 30], hum: [55, 75], lux: [15000, 40000] },
    model: { shape: "fruiting", leaf: "#4f8f3a", fruit: "#d8432f" },
  },
  Basil: {
    ranges: { soil: [50, 70], temp: [18, 28], hum: [40, 65], lux: [10000, 30000] },
    model: { shape: "herb", leaf: "#3f8f3a", fruit: "#3f8f3a" },
  },
  Lettuce: {
    ranges: { soil: [60, 80], temp: [15, 22], hum: [50, 70], lux: [8000, 20000] },
    model: { shape: "rosette", leaf: "#8bc34a", fruit: "#8bc34a" },
  },
  "Chili pepper": {
    ranges: { soil: [45, 65], temp: [22, 32], hum: [50, 70], lux: [15000, 40000] },
    model: { shape: "pod", leaf: "#3f8a36", fruit: "#d62f1f" },
  },
};

/** Ranges for a plant id when no catalog entry is known: the built-in ones, else Tomato's. */
export const defaultRanges = (id: string): FullRanges => (BUILTIN[id] ?? BUILTIN[DEFAULT_SPECIES]).ranges;

const HEX = /^#[0-9a-fA-F]{6}$/;
export const isColor = (v: unknown): v is string => typeof v === "string" && HEX.test(v);
const isShape = (v: unknown): v is Shape => typeof v === "string" && (SHAPES as readonly string[]).includes(v);

/** A plant type document from Firestore, or null when it is malformed (it is then ignored). */
export function toPlantTypeDoc(id: string, d: unknown): PlantTypeDoc | null {
  if (!d || typeof d !== "object") return null;
  const raw = d as { name?: { th?: unknown; en?: unknown }; ranges?: Record<string, unknown>; model?: { shape?: unknown; leaf?: unknown; fruit?: unknown } };
  const ranges = {} as FullRanges;
  for (const m of METRICS) {
    const r = raw.ranges?.[m.k];
    if (!Array.isArray(r) || r.length !== 2 || typeof r[0] !== "number" || typeof r[1] !== "number" || !validRange(m, r[0], r[1])) return null;
    ranges[m.k as MetricKey] = [r[0], r[1]];
  }
  const model = raw.model;
  if (!model || !isShape(model.shape) || !isColor(model.leaf) || !isColor(model.fruit)) return null;
  const nm = (v: unknown) => (typeof v === "string" ? v.trim().slice(0, MAX_NAME) : "");
  return { id, name: { th: nm(raw.name?.th), en: nm(raw.name?.en) }, ranges, model: { shape: model.shape, leaf: model.leaf, fruit: model.fruit } };
}

/** The built-ins (changed by their saved document, if any) followed by the custom types, by name. */
export function buildCatalog(docs: PlantTypeDoc[]): PlantType[] {
  const byId = new Map(docs.map((d) => [d.id, d]));
  const builtins = Object.entries(BUILTIN).map(([id, b]): PlantType => {
    const o = byId.get(id);
    return { id, name: o?.name ?? { th: "", en: "" }, ranges: o?.ranges ?? b.ranges, model: o?.model ?? b.model, builtin: true, saved: !!o };
  });
  const label = (d: PlantTypeDoc) => d.name.th || d.name.en || d.id;
  const customs = docs
    .filter((d) => !(d.id in BUILTIN))
    .sort((a, b) => label(a).localeCompare(label(b)) || a.id.localeCompare(b.id))
    .map((d): PlantType => ({ ...d, builtin: false, saved: true }));
  return [...builtins, ...customs];
}

export const findType = (types: PlantType[], id: string) => types.find((t) => t.id === id);

/** Ranges of a plant id from the catalog; built-in or Tomato ranges when the type no longer exists. */
export const rangesFor = (types: PlantType[], id: string): FullRanges => findType(types, id)?.ranges ?? defaultRanges(id);

export const modelFor = (types: PlantType[], id: string): PlantModel => (findType(types, id) ?? { model: BUILTIN[DEFAULT_SPECIES].model }).model;

/**
 * Display name in the chosen language, falling back to the other language, then to the built-in translation
 * (`builtinName`), then to the id (a type that was deleted while pots still use it).
 */
export function plantName(types: PlantType[], id: string, lang: "th" | "en", builtinName: (id: string) => string): string {
  const t = findType(types, id);
  if (!t) return BUILTIN[id] ? builtinName(id) : id;
  return t.name[lang] || t.name[lang === "th" ? "en" : "th"] || (t.builtin ? builtinName(id) : id);
}
