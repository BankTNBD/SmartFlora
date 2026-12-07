"use client";
// Writes the dashboard owns (see cloud/firestore.rules): greenhouse name, pot order and floor positions, auto/manual mode,
// switch commands, pot name, plant, ranges and archived, removing a pot, which pot a camera watches, and the plant types.
import { addDoc, arrayRemove, collection, deleteDoc, deleteField, doc, serverTimestamp, setDoc, updateDoc, writeBatch } from "firebase/firestore";
import { db } from "./firebase";
import { METRICS, type FullRanges, type MetricKey, type Range } from "./model";
import { MAX_NAME, type Name, type PlantModel } from "./plants";
import { COMMAND_TTL_S, type Actuator, type Mode } from "./station";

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

/** Point a camera at a pot, or at none (null). A pot has one camera, so `others` already on that pot are unpaired. */
export function pairCamera(gw: string, id: string, nodeId: string | null, others: string[] = []) {
  const camera = (c: string) => doc(db, "gateways", gw, "cameras", c);
  const batch = writeBatch(db);
  for (const other of others) batch.update(camera(other), { node_id: deleteField() });
  batch.update(camera(id), { node_id: nodeId ?? deleteField() });
  return batch.commit();
}

/** Remove an old pot: its document, its place in the greenhouse and the link of `cameras` to it. The readings stay until
 *  they expire. A node that sends data again comes back as a new pot. */
export function deletePot(gw: string, id: string, cameras: string[] = []) {
  const batch = writeBatch(db);
  batch.delete(node(gw, id));
  batch.update(gateway(gw), { layout: arrayRemove(id), [`positions.${id}`]: deleteField() });
  for (const camera of cameras) batch.update(doc(db, "gateways", gw, "cameras", camera), { node_id: deleteField() });
  return batch.commit();
}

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

/** Ask the gateway to run the pump and fan itself (auto) or by hand (manual). */
export const saveMode = (gw: string, mode: Mode) => updateDoc(gateway(gw), { control_config: { mode } });

// A uuid for a command's document id. crypto.randomUUID needs a secure context (https or localhost); this also works
// when the dashboard is opened by IP address.
export const newCommandId = () =>
  "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) => (Number(c) ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (Number(c) / 4)))).toString(16));

/** Switch the pump or fan (manual mode). `id` is a new command id; the gateway writes its answer on that document. */
export const sendCommand = (gw: string, id: string, actuator: Actuator, on: boolean) =>
  setDoc(doc(db, "gateways", gw, "commands", id), { actuator, state: on ? "on" : "off", ts: serverTimestamp(), ttl_s: COMMAND_TTL_S });
