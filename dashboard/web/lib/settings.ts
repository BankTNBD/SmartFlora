"use client";
// Settings only (docs/design/DESIGN.md §4.4): language and selected greenhouse, in localStorage.
// Storage can be unavailable (private mode), so the latest value is also kept in memory.
import { useEffect, useSyncExternalStore } from "react";
import type { Lang } from "./i18n";

const KEY = "sf-web-v1";
const listeners = new Set<() => void>();
let memory: string | null = null;

const read = (): string | null => {
  if (memory !== null) return memory;
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
};
const subscribe = (cb: () => void) => {
  listeners.add(cb);
  return () => void listeners.delete(cb);
};

export interface Settings {
  lang: Lang;
  curId: string | null; // selected greenhouse (gateway id)
  curNode: string | null; // selected pot (node id)
}

function parse(raw: string | null): Settings {
  try {
    const d = JSON.parse(raw ?? "null");
    return {
      lang: d?.lang === "en" ? "en" : "th",
      curId: typeof d?.curId === "string" ? d.curId : null,
      curNode: typeof d?.curNode === "string" ? d.curNode : null,
    };
  } catch {
    return { lang: "th", curId: null, curNode: null };
  }
}

export function useSettings(): [Settings, (patch: Partial<Settings>) => void] {
  const raw = useSyncExternalStore(subscribe, read, () => null);
  const settings = parse(raw);
  // <html lang> follows the chosen language (the server renders "th"), for screen readers and hyphenation.
  useEffect(() => {
    document.documentElement.lang = settings.lang;
  }, [settings.lang]);
  const update = (patch: Partial<Settings>) => {
    memory = JSON.stringify({ ...settings, ...patch });
    try {
      localStorage.setItem(KEY, memory);
    } catch {}
    listeners.forEach((l) => l());
  };
  return [settings, update];
}
