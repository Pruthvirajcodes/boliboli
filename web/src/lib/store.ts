import { createCollection, localOnlyCollectionOptions } from "@tanstack/react-db";
import type { CallStatus, Fact, LiveEvent, Shop } from "./types";

export type Line = { speaker: "agent" | "vendor"; said: string; said_en: string };

export type CallCard = {
  id: string;
  order: number;
  shop: Shop;
  status: CallStatus;
  lines: Line[];
  fact: Fact | null;
  previous: number | null;
  anchor: { anchor: number; ask: number } | null;
  reason: string | null;
};

export type IndexCard = { id: string; order: number; fact: Fact };

/** Live call cards, updated in place as events stream in. */
export const calls = createCollection(
  localOnlyCollectionOptions<CallCard, string>({ id: "calls", getKey: (c) => c.id }),
);

/** Answers that came from the public index with zero calls. */
export const indexHits = createCollection(
  localOnlyCollectionOptions<IndexCard, string>({ id: "index-hits", getKey: (c) => c.id }),
);

export function clearResults() {
  if (calls.size) calls.delete([...calls.keys()]);
  if (indexHits.size) indexHits.delete([...indexHits.keys()]);
}

export function applyEvent(event: LiveEvent) {
  switch (event.type) {
    case "index_hit":
      indexHits.insert({ id: event.fact.shop.id, order: indexHits.size, fact: event.fact });
      break;
    case "call_started":
      calls.insert({
        id: event.call_id,
        order: calls.size,
        shop: event.shop,
        status: "dialing",
        lines: [],
        fact: null,
        previous: null,
        anchor: null,
        reason: null,
      });
      break;
    case "line":
      calls.update(event.call_id, (c) => {
        c.status = "live";
        c.lines.push({ speaker: event.speaker, said: event.said, said_en: event.said_en });
      });
      break;
    case "quote":
      calls.update(event.call_id, (c) => {
        c.fact = event.fact;
        c.previous = event.previous ?? null;
      });
      break;
    case "anchor":
      calls.update(event.call_id, (c) => {
        c.anchor = { anchor: event.anchor, ask: event.ask };
      });
      break;
    case "call_ended":
      calls.update(event.call_id, (c) => {
        c.status = event.status ?? "done";
        c.reason = event.reason ?? null;
      });
      break;
    case "done":
      break;
  }
}
