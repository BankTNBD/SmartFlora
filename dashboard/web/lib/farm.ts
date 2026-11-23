"use client";
import { Bytes, collection, doc, limit, onSnapshot, orderBy, query, Timestamp, where, type DocumentData } from "firebase/firestore";
import { useEffect, useRef, useState } from "react";
import { db } from "./firebase";
import { METRICS, toSpecies, validRange, type MetricKey, type Ranges } from "./model";
import type { Pot, Readings } from "./pots";

/** A greenhouse = one gateway. `name` and `layout` are the dashboard's; the gateway only creates the document. */
export interface Greenhouse {
  id: string; // gateway_id, "gw-" + MAC
  suffix: string; // last 4 hex digits, for the default name
  name: string | null;
  layout: string[]; // node ids in display order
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

function toGreenhouse(id: string, d: DocumentData): Greenhouse {
  return {
    id,
    suffix: id.slice(-4).toUpperCase(),
    name: typeof d.name === "string" && d.name ? d.name.slice(0, 24) : null,
    layout: Array.isArray(d.layout) ? d.layout.filter((x: unknown): x is string => typeof x === "string") : [],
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
  const state = d.status?.state === "online" || d.status?.state === "offline" ? d.status.state : null;
  return {
    id,
    name: typeof d.config?.name === "string" && d.config.name ? d.config.name.slice(0, 24) : null,
    plant: toSpecies(d.config?.plant),
    ranges: toRanges(d.config?.ranges),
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
  const first = useRef(true);

  useEffect(
    () =>
      onSnapshot(
        collection(db, "gateways"),
        (snap) => {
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

  return { greenhouses, events, error };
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
          const list = snap.docs.map((d) => toPot(d.id, d.data()));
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

/** One pot's samples since `windowMs` ago, oldest first. */
export function useHistory(gatewayId: string | null, nodeId: string | null, windowMs: number) {
  const [samples, setSamples] = useState<Sample[]>([]);
  const [error, setError] = useState<FarmError | null>(null);

  useEffect(() => {
    if (!gatewayId || !nodeId) return;
    const since = Timestamp.fromMillis(Date.now() - windowMs);
    const q = query(
      collection(db, "gateways", gatewayId, "nodes", nodeId, "readings"),
      where("ts", ">=", since),
      orderBy("ts", "asc"),
      limit(3000),
    );
    return onSnapshot(
      q,
      (snap) => {
        setError(null);
        setSamples(
          snap.docs.flatMap((d) => {
            const ts = toDate(d.data().ts);
            return ts ? [{ ts, readings: (d.data().readings ?? {}) as Readings }] : [];
          }),
        );
      },
      (e) => setError(toError(e)),
    );
  }, [gatewayId, nodeId, windowMs]);

  return { samples: gatewayId && nodeId ? samples : [], error };
}

/** A pot's newest picture, from its own ESP32-CAM. */
export interface PotImage {
  src: string; // data: URL
  ts: Date;
}

/** The pot's newest picture, live; null until one has arrived. */
export function useCamera(gatewayId: string | null, nodeId: string | null) {
  const key = gatewayId && nodeId ? gatewayId + "/" + nodeId : null;
  const [state, setState] = useState<{ key: string; image: PotImage | null }>({ key: "", image: null });

  useEffect(() => {
    if (!gatewayId || !nodeId || !key) return;
    return onSnapshot(
      doc(db, "gateways", gatewayId, "nodes", nodeId, "camera", "latest"),
      (snap) => {
        const d = snap.data();
        const ts = toDate(d?.ts);
        setState({ key, image: d && ts && d.jpeg instanceof Bytes ? { src: "data:image/jpeg;base64," + d.jpeg.toBase64(), ts } : null });
      },
      () => setState({ key, image: null }), // no picture is not an error worth a banner; denied is reported by the other reads
    );
  }, [key, gatewayId, nodeId]);

  return state.key === key ? state.image : null;
}
