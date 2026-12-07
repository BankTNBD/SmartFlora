"use client";
import { Bytes, collection, limit, onSnapshot, orderBy, query, Timestamp, where, type DocumentData } from "firebase/firestore";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Camera } from "./cameras";
import { db } from "./firebase";
import { toAlert, type AlertEntry } from "./history";
import { METRICS, validRange, type MetricKey, type Ranges } from "./model";
import { toPos, type Pos } from "./layout";
import { buildCatalog, DEFAULT_SPECIES, defaultRanges, toPlantTypeDoc, type PlantTypeDoc } from "./plants";
import { isLeftover, type Pot, type Readings } from "./pots";
import { isMode, toCommand, toControl, toTank, type Command, type Control, type Mode, type Tank } from "./station";

/** A greenhouse = one gateway. `name`, `layout`, `positions` and `desiredMode` are the dashboard's; `tank` and `control` the gateway's. */
export interface Greenhouse {
  id: string; // gateway_id, "gw-" + MAC
  suffix: string; // last 4 hex digits, for the default name
  name: string | null;
  layout: string[]; // node ids in display order
  positions: Record<string, Pos>; // where a pot stands on the 3D floor, by node id; pots without one use the automatic grid
  desiredMode: Mode | null; // control_config.mode: what the user asked the gateway to do
  tank: Tank | null;
  control: Control | null;
}

export type FarmEvent =
  | { ts: Date; kind: "connected"; n: number }
  | { ts: Date; kind: "node"; gateway: string; node: string; state: "online" | "offline" };

/** A failed read; `denied` means the signed-in account is not on the allowlist. */
export interface FarmError {
  denied: boolean;
  message: string;
}
const toError = (e: { code?: string; message: string }): FarmError => ({ denied: e.code === "permission-denied", message: e.message });

export interface Sample {
  ts: Date;
  readings: Readings;
}

const toDate = (v: unknown): Date | null => (v instanceof Timestamp ? v.toDate() : null);

function toPositions(raw: unknown): Record<string, Pos> {
  const out: Record<string, Pos> = {};
  if (!raw || typeof raw !== "object") return out;
  for (const [id, v] of Object.entries(raw)) {
    const pos = toPos(v);
    if (pos) out[id] = pos;
  }
  return out;
}

function toGreenhouse(id: string, d: DocumentData): Greenhouse {
  return {
    id,
    suffix: id.slice(-4).toUpperCase(),
    name: typeof d.name === "string" && d.name ? d.name.slice(0, 24) : null,
    layout: Array.isArray(d.layout) ? d.layout.filter((x: unknown): x is string => typeof x === "string") : [],
    positions: toPositions(d.positions),
    desiredMode: isMode(d.control_config?.mode) ? d.control_config.mode : null,
    tank: toTank(d.tank),
    control: toControl(d.control),
  };
}

function toRanges(raw: unknown): Ranges {
  const out: Ranges = {};
  if (!raw || typeof raw !== "object") return out;
  for (const m of METRICS) {
    const r = (raw as Record<string, unknown>)[m.k];
    if (Array.isArray(r) && r.length === 2 && typeof r[0] === "number" && typeof r[1] === "number" && validRange(m, r[0], r[1]))
      out[m.k as MetricKey] = [r[0], r[1]];
  }
  return out;
}

function toPot(id: string, d: DocumentData): Pot {
  const plant = typeof d.config?.plant === "string" && d.config.plant ? d.config.plant : DEFAULT_SPECIES;
  const state = d.status?.state === "online" || d.status?.state === "offline" ? d.status.state : null;
  return {
    id,
    name: typeof d.config?.name === "string" && d.config.name ? d.config.name.slice(0, 24) : null,
    plant,
    plantRanges: defaultRanges(plant), // replaced with the catalog's once it is known
    ranges: toRanges(d.config?.ranges),
    archived: d.config?.archived === true,
    ts: toDate(d.latest?.ts),
    readings: d.latest?.readings ?? null,
    state,
  };
}

/** Live greenhouses (gateways) from Firestore. */
export function useGreenhouses() {
  const [greenhouses, setGreenhouses] = useState<Greenhouse[] | null>(null);
  const [events, setEvents] = useState<FarmEvent[]>([]);
  const [error, setError] = useState<FarmError | null>(null);
  const [fromCache, setFromCache] = useState(false);
  const first = useRef(true);

  useEffect(
    () =>
      onSnapshot(
        collection(db, "gateways"),
        { includeMetadataChanges: true },
        (snap) => {
          setFromCache(snap.metadata.fromCache); // true while the connection to Firestore is down
          const gs = snap.docs.map((d) => toGreenhouse(d.id, d.data())).sort((a, b) => a.id.localeCompare(b.id));
          if (first.current) {
            first.current = false;
            setEvents([{ ts: new Date(), kind: "connected", n: gs.length }]);
          }
          setError(null);
          setGreenhouses(gs);
        },
        (e) => setError(toError(e)),
      ),
    [],
  );

  return { greenhouses, events, error, offline: fromCache };
}

/** The pots (nodes) of the given greenhouses, live, plus node online/offline changes seen since the page opened. */
export function usePots(gatewayIds: string[]) {
  const [pots, setPots] = useState<Record<string, Pot[]>>({});
  const [events, setEvents] = useState<FarmEvent[]>([]);
  const [error, setError] = useState<FarmError | null>(null);
  const states = useRef(new Map<string, Pot["state"]>());
  const primed = useRef(new Set<string>());
  const key = gatewayIds.join(",");

  useEffect(() => {
    const unsubs = (key ? key.split(",") : []).map((gw) =>
      onSnapshot(
        collection(db, "gateways", gw, "nodes"),
        (snap) => {
          const list = snap.docs.filter((d) => !isLeftover(d.data())).map((d) => toPot(d.id, d.data()));
          const fresh: FarmEvent[] = [];
          for (const p of list) {
            const k = gw + "/" + p.id;
            if (primed.current.has(gw) && p.state && states.current.get(k) !== p.state)
              fresh.push({ ts: new Date(), kind: "node", gateway: gw, node: p.id, state: p.state });
            states.current.set(k, p.state);
          }
          primed.current.add(gw);
          if (fresh.length) setEvents((old) => [...fresh, ...old].slice(0, 30));
          setError(null);
          setPots((old) => ({ ...old, [gw]: list }));
        },
        (e) => setError(toError(e)),
      ),
    );
    return () => unsubs.forEach((u) => u());
  }, [key]);

  return { pots, events, error };
}

// A 24 h window at one upload per 30 s is about 2,900 samples; keep headroom without letting a query run away.
const HISTORY_LIMIT = 3000;

/**
 * The samples of one history collection in the last `windowMs`, oldest first. `now` slides the window while the page
 * stays open (the query itself is fixed when subscribed, so it only ever receives new samples). If the query hits its
 * limit, the newest samples are the ones kept. `path` is the collection's path, or null to read nothing.
 */
function useSamples(path: string | null, windowMs: number, now: number) {
  const key = path ? `${path}/${windowMs}` : null;
  // Tagged with the key it was read for, so the previous pot's samples never show under the new one.
  const [state, setState] = useState<{ key: string; samples: Sample[]; error: FarmError | null }>({ key: "", samples: [], error: null });

  useEffect(() => {
    if (!path || !key) return;
    const since = Timestamp.fromMillis(Date.now() - windowMs);
    const q = query(collection(db, path), where("ts", ">=", since), orderBy("ts", "desc"), limit(HISTORY_LIMIT));
    return onSnapshot(
      q,
      (snap) => {
        const samples = snap.docs.flatMap((d) => {
          const ts = toDate(d.data().ts);
          return ts ? [{ ts, readings: (d.data().readings ?? {}) as Readings }] : [];
        });
        setState({ key, samples: samples.reverse(), error: null });
      },
      (e) => setState({ key, samples: [], error: toError(e) }),
    );
  }, [key, path, windowMs]);

  const current = state.key === key ? state : null;
  const samples = useMemo(() => {
    const all = current?.samples ?? [];
    if (!now) return all;
    const from = now - windowMs;
    const first = all.findIndex((s) => s.ts.getTime() >= from);
    return first === 0 ? all : first < 0 ? [] : all.slice(first);
  }, [current, now, windowMs]);

  return { samples, error: current?.error ?? null };
}

/** One pot's sensor history. */
export const useHistory = (gatewayId: string | null, nodeId: string | null, windowMs: number, now: number) =>
  useSamples(gatewayId && nodeId ? `gateways/${gatewayId}/nodes/${nodeId}/readings` : null, windowMs, now);

/** The water tank's history. */
export const useTankHistory = (gatewayId: string | null, windowMs: number, now: number) =>
  useSamples(gatewayId ? `gateways/${gatewayId}/tank_readings` : null, windowMs, now);

/** The newest switch commands of a greenhouse, with the gateway's answers as they arrive. */
export function useCommands(gatewayId: string) {
  const [commands, setCommands] = useState<Command[]>([]);
  useEffect(
    () =>
      onSnapshot(
        query(collection(db, "gateways", gatewayId, "commands"), orderBy("ts", "desc"), limit(10)),
        (snap) => setCommands(snap.docs.flatMap((d) => toCommand(d.id, d.data({ serverTimestamps: "estimate" })) ?? [])),
        () => setCommands([]), // denied is reported by the other reads
      ),
    [gatewayId],
  );
  return commands;
}

/** The pump and fan's past states, oldest first: one per change, the newest 500. */
export function useControlHistory(gatewayId: string) {
  const [state, setState] = useState<{ key: string; states: Control[]; error: FarmError | null }>({ key: "", states: [], error: null });
  useEffect(
    () =>
      onSnapshot(
        query(collection(db, "gateways", gatewayId, "control_history"), orderBy("ts", "desc"), limit(500)),
        (snap) => setState({ key: gatewayId, states: snap.docs.flatMap((d) => toControl(d.data()) ?? []).reverse(), error: null }),
        (e) => setState({ key: gatewayId, states: [], error: toError(e) }),
      ),
    [gatewayId],
  );
  return state.key === gatewayId ? state : { key: gatewayId, states: [], error: null };
}

const ALERT_LIMIT = 30;

export type GatewayAlert = AlertEntry & { gateway: string };

/** The newest alerts the given greenhouses' gateways recorded, newest first. */
export function useAlertHistory(gatewayIds: string[]) {
  const [byGateway, setByGateway] = useState<Record<string, GatewayAlert[]>>({});
  const [error, setError] = useState<FarmError | null>(null);
  const key = gatewayIds.join(",");

  useEffect(() => {
    const unsubs = (key ? key.split(",") : []).map((gw) =>
      onSnapshot(
        query(collection(db, "gateways", gw, "alerts"), orderBy("ts", "desc"), limit(ALERT_LIMIT)),
        (snap) => {
          const list = snap.docs.flatMap((d) => {
            const a = toAlert(d.id, d.data());
            return a ? [{ ...a, gateway: gw }] : [];
          });
          setError(null);
          setByGateway((old) => ({ ...old, [gw]: list }));
        },
        (e) => setError(toError(e)),
      ),
    );
    return () => unsubs.forEach((u) => u());
  }, [key]);

  const alerts = useMemo(() => Object.values(byGateway).flat().sort((a, b) => b.ts.getTime() - a.ts.getTime()).slice(0, ALERT_LIMIT), [byGateway]);
  return { alerts, error };
}

/** A greenhouse's cameras with their newest pictures, live. */
export function useCameras(gatewayId: string | null): Camera[] {
  const [state, setState] = useState<{ key: string; cameras: Camera[] }>({ key: "", cameras: [] });

  useEffect(() => {
    if (!gatewayId) return;
    return onSnapshot(
      collection(db, "gateways", gatewayId, "cameras"),
      (snap) => {
        const cameras = snap.docs
          .map((d): Camera => {
            const data = d.data();
            const ts = toDate(data.ts);
            return {
              id: d.id,
              nodeId: typeof data.node_id === "string" ? data.node_id : null,
              image: ts && data.jpeg instanceof Bytes ? { src: "data:image/jpeg;base64," + data.jpeg.toBase64(), ts } : null,
            };
          })
          .sort((a, b) => a.id.localeCompare(b.id));
        setState({ key: gatewayId, cameras });
      },
      () => setState({ key: gatewayId, cameras: [] }), // no picture is not an error worth a banner; denied is reported by the other reads
    );
  }, [gatewayId]);

  return useMemo(() => (state.key === gatewayId ? state.cameras : []), [state, gatewayId]);
}

/** The plant types: the built-ins plus whatever is saved in Firestore. `error` is set when they cannot be read (the built-ins still work). */
export function usePlantTypes() {
  const [state, setState] = useState<{ docs: PlantTypeDoc[]; error: FarmError | null }>({ docs: [], error: null });
  useEffect(
    () =>
      onSnapshot(
        collection(db, "plant_types"),
        (snap) => setState({ docs: snap.docs.flatMap((d) => toPlantTypeDoc(d.id, d.data()) ?? []), error: null }),
        (e) => setState({ docs: [], error: toError(e) }),
      ),
    [],
  );
  const types = useMemo(() => buildCatalog(state.docs), [state.docs]);
  return { types, error: state.error };
}
