import { PhoneOff, ShieldCheck, TrendingDown } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { ago, LANGUAGE, rupees } from "../lib/format";
import type { CallCard as Call, IndexCard } from "../lib/store";
import { PriceBlock } from "./PriceBlock";

const STATUS: Record<Call["status"], string> = {
  dialing: "Dialing",
  live: "On the call",
  done: "Call ended",
  busy: "Busy",
  switched_off: "Switched off",
  callback: "Callback set",
};

function Shell({ children, muted }: { children: React.ReactNode; muted?: boolean }) {
  return (
    <motion.article
      layout
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: muted ? 0.6 : 1, y: 0 }}
      transition={{ type: "spring", stiffness: 300, damping: 30 }}
      className="rounded-3xl border border-line bg-white p-4 shadow-[0_1px_0_var(--color-line)]"
    >
      {children}
    </motion.article>
  );
}

export function IndexHitCard({ card }: { card: IndexCard }) {
  const { fact } = card;
  return (
    <Shell>
      <header className="flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">{fact.shop.name}</h3>
          <p className="text-sm text-ink-soft">{fact.shop.area}</p>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-win/10 px-2.5 py-1 text-xs font-semibold text-win">
          <ShieldCheck size={14} /> Verified {ago(fact.verified_at)}
        </span>
      </header>
      <p className="mt-1 text-xs text-ink-soft">From the public index. Zero calls made.</p>
      <PriceBlock fact={fact} />
    </Shell>
  );
}

export function CallCardView({ call }: { call: Call }) {
  const [original, setOriginal] = useState(false);
  const lang = LANGUAGE[call.shop.language];
  const failed = call.status === "busy" || call.status === "switched_off";
  const lines = call.lines.slice(-3);

  return (
    <Shell muted={failed}>
      <header className="flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">{call.shop.name}</h3>
          <p className="text-sm text-ink-soft">{call.shop.phone}</p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <span
            title={lang.name}
            className="rounded-full bg-ink px-2.5 py-1 text-xs font-semibold text-booth"
          >
            {lang.native}
          </span>
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-soft">
            {call.status === "live" && (
              <span className="size-2 animate-pulse rounded-full bg-miss" aria-hidden />
            )}
            {failed && <PhoneOff size={13} />}
            {STATUS[call.status]}
          </span>
        </div>
      </header>

      {call.anchor && (
        <p className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-booth px-3 py-1 text-xs font-semibold">
          <TrendingDown size={14} /> Anchor {rupees(call.anchor.anchor)}, asked{" "}
          {rupees(call.anchor.ask)}
        </p>
      )}

      {call.fact && <PriceBlock fact={call.fact} previous={call.previous} />}

      {call.reason && <p className="mt-2 text-sm text-ink-soft">{call.reason}</p>}

      {lines.length > 0 && (
        <div className="mt-3 border-t border-line pt-3">
          <ul className="space-y-1.5 text-sm" aria-live="polite">
            {lines.map((l, i) => (
              <li key={call.lines.length - lines.length + i} className="flex gap-2">
                <span className="w-12 shrink-0 pt-0.5 text-xs font-semibold text-ink-soft">
                  {l.speaker === "agent" ? "Agent" : "Shop"}
                </span>
                <span className={l.speaker === "vendor" ? "font-medium" : "text-ink-soft"}>
                  {original ? l.said : l.said_en}
                </span>
              </li>
            ))}
          </ul>
          <button
            type="button"
            onClick={() => setOriginal((o) => !o)}
            className="mt-2 text-xs font-semibold underline underline-offset-2"
          >
            {original ? "Show English" : `Show ${lang.name}`}
          </button>
        </div>
      )}
    </Shell>
  );
}
