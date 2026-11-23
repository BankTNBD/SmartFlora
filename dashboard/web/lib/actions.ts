"use client";
// Writes the dashboard owns (see cloud/firestore.rules): greenhouse name, pot order and floor positions, pot name, plant, ranges and archived.
import { addDoc, collection, deleteDoc, deleteField, doc, setDoc, updateDoc } from "firebase/firestore";
import { db } from "./firebase";
import { METRICS, type FullRanges, type MetricKey, type Range } from "./model";
import { MAX_NAME, type Name, type PlantModel } from "./plants";

const gateway = (gw: string) => doc(db, "gateways", gw);
const node = (gw: string, id: string) => doc(db, "gateways", gw, "nodes", id);

export const saveGatewayName = (gw: string, name: string) => setDoc(gateway(gw), { name: name.trim().slice(0, 24) }, { merge: true });
/** Where the pots stand on the greenhouse floor (by node id), or null to go back to the automatic grid. */
export const savePositions = (gw: string, positions: Record<string, readonly [number, number]> | null) =>
  updateDoc(gateway(gw), { positions: positions ? Object.fromEntries(Object.entries(positions).map(([id, p]) => [id, [p[0], p[1]]])) : deleteField() });
export const saveLayout = (gw: string, layout: string[]) => setDoc(gateway(gw), { layout }, { merge: true });

export const savePotName = (gw: string, id: string, name: string) =>
  updateDoc(node(gw, id), { "config.name": name.trim() ? name.trim().slice(0, 24) : deleteField() });
export const savePlant = (gw: string, id: string, plant: string) => updateDoc(node(gw, id), { "config.plant": plant });
/** A range, or null to go back to the plant's default. */
export const saveRange = (gw: string, id: string, k: MetricKey, range: Range | null) =>
  updateDoc(node(gw, id), { [`config.ranges.${k}`]: range ? [range[0], range[1]] : deleteField() });
/** Hide a pot (node) from the dashboard, or bring it back. Nodes cannot be deleted, so this is how a retired one is dropped. */
export const saveArchived = (gw: string, id: string, archived: boolean) =>
  updateDoc(node(gw, id), { "config.archived": archived ? true : deleteField() });

export interface PlantTypeInput {
  name: Name;
  ranges: FullRanges;
  model: PlantModel;
}

const plantTypeData = (t: PlantTypeInput) => ({
  name: Object.fromEntries((["th", "en"] as const).flatMap((l) => (t.name[l].trim() ? [[l, t.name[l].trim().slice(0, MAX_NAME)]] : []))),
  ranges: Object.fromEntries(METRICS.map((m) => [m.k, [t.ranges[m.k][0], t.ranges[m.k][1]]])),
  model: { shape: t.model.shape, leaf: t.model.leaf.toLowerCase(), fruit: t.model.fruit.toLowerCase() },
});

/** Saves a plant type: replaces `plant_types/{id}`, or creates a new one when `id` is null. Resolves with the id. */
export async function savePlantType(id: string | null, t: PlantTypeInput): Promise<string> {
  if (id) {
    await setDoc(doc(db, "plant_types", id), plantTypeData(t));
    return id;
  }
  return (await addDoc(collection(db, "plant_types"), plantTypeData(t))).id;
}

/** Deletes a custom plant type, or the saved changes of a built-in one (which then goes back to its defaults). */
export const deletePlantType = (id: string) => deleteDoc(doc(db, "plant_types", id));
