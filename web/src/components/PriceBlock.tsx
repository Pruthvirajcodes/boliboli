import { MessageCircle } from "lucide-react";
import { monthlyTotal, rupees, whatsappLink } from "../lib/format";
import type { Fact } from "../lib/types";
import { ClipButton } from "./ClipButton";

/** The hidden costs, the vendor's own words, and the clip that proves them. */
export function PriceBlock({ fact }: { fact: Fact }) {
  const costs = fact.costs ?? [];
  return (
    <div className="space-y-3 pt-3">
      {costs.length > 0 && (
        <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-ink-soft">Rent</dt>
          <dd className="text-right font-semibold">{rupees(fact.amount)}</dd>
          {costs.map((c) => (
            <div key={c.label} className="contents">
              <dt className="text-ink-soft">
                {c.label}
                {c.note ? <span className="opacity-70"> ({c.note})</span> : null}
              </dt>
              <dd className="text-right font-semibold">
                {c.amount ? rupees(c.amount) : "Included"}
              </dd>
            </div>
          ))}
          <dt className="border-t border-dashed border-line pt-2 font-bold">Monthly total</dt>
          <dd className="border-t border-dashed border-line pt-2 text-right font-extrabold">
            {rupees(monthlyTotal(fact))}
          </dd>
        </dl>
      )}

      <blockquote className="rounded-2xl bg-brand-soft px-3 py-2 text-sm">
        <p className="font-semibold">“{fact.said}”</p>
        {fact.said !== fact.said_en && <p className="mt-0.5 text-ink-soft">{fact.said_en}</p>}
      </blockquote>

      <div className="flex flex-wrap gap-2">
        <ClipButton src={fact.clip_url} label={`${fact.shop.name} quote`} />
        <a
          href={whatsappLink(fact)}
          target="_blank"
          rel="noreferrer"
          className="inline-flex h-10 items-center gap-2 rounded-full bg-paper px-4 text-sm font-semibold active:scale-95 transition"
        >
          <MessageCircle size={16} strokeWidth={2.5} />
          Share on WhatsApp
        </a>
      </div>
    </div>
  );
}
