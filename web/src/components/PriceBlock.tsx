import { MessageCircle } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { monthlyTotal, rupees, whatsappLink } from "../lib/format";
import type { Fact } from "../lib/types";
import { ClipButton } from "./ClipButton";

/** The headline price, its hidden costs, and the clip that proves it. */
export function PriceBlock({ fact, previous }: { fact: Fact; previous?: number | null }) {
  const costs = fact.costs ?? [];
  return (
    <div className="mt-3 space-y-3">
      <div className="flex items-baseline gap-3">
        <AnimatePresence mode="popLayout" initial={false}>
          <motion.span
            key={fact.amount}
            initial={{ y: 16, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: -16, opacity: 0 }}
            transition={{ type: "spring", stiffness: 380, damping: 28 }}
            className="text-3xl font-bold tracking-tight"
          >
            {rupees(fact.amount)}
          </motion.span>
        </AnimatePresence>
        {previous ? (
          <span className="text-lg font-medium text-ink-soft line-through decoration-2">
            {rupees(previous)}
          </span>
        ) : null}
        <span className="text-sm text-ink-soft">/ month</span>
      </div>

      {costs.length > 0 && (
        <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
          {costs.map((c) => (
            <div key={c.label} className="contents">
              <dt className="text-ink-soft">
                {c.label}
                {c.note ? <span className="opacity-70"> ({c.note})</span> : null}
              </dt>
              <dd className="text-right font-medium">{c.amount ? rupees(c.amount) : "Included"}</dd>
            </div>
          ))}
          <dt className="border-t border-line pt-1 font-semibold">Monthly total</dt>
          <dd className="border-t border-line pt-1 text-right font-semibold">
            {rupees(monthlyTotal(fact))}
          </dd>
        </dl>
      )}

      <blockquote className="rounded-xl bg-booth-soft px-3 py-2 text-sm">
        <p className="font-medium">“{fact.said}”</p>
        {fact.said !== fact.said_en && <p className="mt-0.5 text-ink-soft">{fact.said_en}</p>}
      </blockquote>

      <div className="flex flex-wrap gap-2">
        <ClipButton src={fact.clip_url} label={`${fact.shop.name} quote`} />
        <a
          href={whatsappLink(fact)}
          target="_blank"
          rel="noreferrer"
          className="inline-flex h-10 items-center gap-2 rounded-full border-2 border-ink px-4 text-sm font-semibold active:scale-95 transition"
        >
          <MessageCircle size={16} strokeWidth={2.5} />
          Share on WhatsApp
        </a>
      </div>
    </div>
  );
}
