import type { Fact, Intent } from "./types";

export const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;

const LOOKING_FOR = { pg: "Single room PG", medicine: "Medicine", lab: "Lab test slot" } as const;

/** The request restated cleanly: the AI's title, or the rules' version without a key. */
export function rewrite(intent: Intent) {
  if (intent.title) return intent.title;
  // Only rent requests have enough structure to restate; anything else stays as it was said.
  if (intent.category !== "pg") return intent.text;
  const needs = intent.needs ?? [];
  return [
    `${LOOKING_FOR[intent.category]} in ${intent.area}`,
    intent.budget ? `under ${rupees(intent.budget)}` : "",
    needs.length ? `with ${needs.join(" and ").toLowerCase()}` : "",
  ]
    .filter(Boolean)
    .join(", ");
}

export function ago(iso: string) {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? "" : "s"} ago`;
}

/** Rent plus the monthly hidden costs (deposits are shown, not added). */
export function monthlyTotal(fact: Fact) {
  const monthly = (fact.costs ?? []).filter((c) => !/deposit|advance/i.test(c.label));
  return fact.amount + monthly.reduce((sum, c) => sum + c.amount, 0);
}

export function whatsappLink(fact: Fact) {
  const clip = new URL(fact.clip_url, location.origin).toString();
  const text = `${fact.shop.name} (${fact.shop.area}) said ${rupees(fact.amount)}. Hear it: ${clip}`;
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}
