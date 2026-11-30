import { useSyncExternalStore } from "react";
import type { ThreadEvent } from "./types";

/** A chat kept on this device, so it can be reopened after the server forgets it. */
export type PastThread = {
  id: string;
  at: string;
  title: string;
  /** The latest answer's opening sentence. */
  lead: string | null;
  events: ThreadEvent[];
};

const KEY = "boliboli:threads";
const MAX = 30;
const listeners = new Set<() => void>();
let cache: PastThread[] | null = null;

function load(): PastThread[] {
  if (cache) return cache;
  try {
    cache = JSON.parse(localStorage.getItem(KEY) ?? "[]") as PastThread[];
  } catch {
    cache = [];
  }
  return cache;
}

export function savePast(entry: PastThread) {
  cache = [entry, ...load().filter((p) => p.id !== entry.id)].slice(0, MAX);
  // If storage is full, forget the oldest chats until it fits.
  for (let keep = cache.length; keep > 0; keep = Math.floor(keep / 2)) {
    try {
      localStorage.setItem(KEY, JSON.stringify(cache.slice(0, keep)));
      break;
    } catch {
      // Storage blocked or full: the list still works for this visit.
    }
  }
  listeners.forEach((l) => l());
}

export const getPast = (id: string) => load().find((p) => p.id === id) ?? null;

export function usePast() {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => void listeners.delete(l);
    },
    load,
    () => [],
  );
}
