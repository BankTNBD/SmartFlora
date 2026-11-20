"use client";
// Writes the dashboard owns (see cloud/firestore.rules): greenhouse name and pot order, pot name, plant and ranges.
import { deleteField, doc, setDoc, updateDoc } from "firebase/firestore";
import { db } from "./firebase";
import type { MetricKey, Range, Species } from "./model";

const gateway = (gw: string) => doc(db, "gateways", gw);
const node = (gw: string, id: string) => doc(db, "gateways", gw, "nodes", id);

export const saveGatewayName = (gw: string, name: string) => setDoc(gateway(gw), { name: name.trim().slice(0, 24) }, { merge: true });
export const saveLayout = (gw: string, layout: string[]) => setDoc(gateway(gw), { layout }, { merge: true });

export const savePotName = (gw: string, id: string, name: string) =>
  updateDoc(node(gw, id), { "config.name": name.trim() ? name.trim().slice(0, 24) : deleteField() });
export const savePlant = (gw: string, id: string, plant: Species) => updateDoc(node(gw, id), { "config.plant": plant });
/** A range, or null to go back to the plant's default. */
export const saveRange = (gw: string, id: string, k: MetricKey, range: Range | null) =>
  updateDoc(node(gw, id), { [`config.ranges.${k}`]: range ? [range[0], range[1]] : deleteField() });
