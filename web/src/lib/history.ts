import { useSyncExternalStore } from "react";
import type { CallCard, IndexCard } from "./store";
import type { Intent } from "./types";

/** A finished search, kept on this device so it can be reopened later. */
export type PastSearch = {
  id: string;
  at: string;
  intent: Intent;
  best: { amount: number; shop: string } | null;
  calls: CallCard[];
  hits: IndexCard[];
};

const KEY = "boliboli:past";
const MAX = 30;
const listeners = new Set<() => void>();
let cache: PastSearch[] | null = null;

function load(): PastSearch[] {
  if (cache) return cache;
  try {
    cache = JSON.parse(localStorage.getItem(KEY) ?? "[]") as PastSearch[];
  } catch {
    cache = [];
  }
  return cache;
}

export function savePast(entry: PastSearch) {
  cache = [entry, ...load().filter((p) => p.id !== entry.id)].slice(0, MAX);
  try {
    localStorage.setItem(KEY, JSON.stringify(cache));
  } catch {
    // Storage blocked or full: the list still works for this visit.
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
