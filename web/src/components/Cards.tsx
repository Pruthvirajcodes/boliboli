import { ChevronDown, PhoneCall, PhoneOff, ShieldCheck, TrendingDown } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { ago, LANGUAGE, rupees } from "../lib/format";
import type { CallCard as Call, IndexCard } from "../lib/store";
import { PriceBlock } from "./PriceBlock";
import { Rupees } from "./Rupees";

const STATUS: Record<Call["status"], string> = {
  dialing: "Ringing",
  live: "On the call",
  done: "Call ended",
  busy: "Busy",
  switched_off: "Switched off",
  callback: "Calling back later",
};

function Row({
  id,
  children,
  details,
  muted,
  highlight,
}: {
  id?: string;
  children: React.ReactNode;
  details?: React.ReactNode;
  muted?: boolean;
  highlight?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <motion.article
      data-call={id}
      layout
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: muted ? 0.55 : 1, y: 0 }}
      transition={{ type: "spring", stiffness: 300, damping: 30 }}
      className={`overflow-hidden rounded-3xl bg-white shadow-[0_10px_30px_-20px_rgb(20_27_61/0.35)] ring-1 ring-line ${highlight ? "ring-2 ring-brand" : ""}`}
    >
      <button
        type="button"
        disabled={!details}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={details ? open : undefined}
        className="block w-full p-4 text-left disabled:cursor-default"
      >
        {children}
        {details && (
          <span className="mt-3 flex items-center justify-center gap-1 text-xs font-semibold text-ink-soft">
            {open ? "Hide details" : "Details and recording"}
            <ChevronDown size={14} className={open ? "rotate-180 transition" : "transition"} />
          </span>
        )}
      </button>
      <AnimatePresence initial={false}>
        {open && details && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="border-t border-dashed border-line"
          >
            <div className="p-4 pt-1">{details}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.article>
  );
}

function Price({ amount, previous }: { amount: number; previous?: number | null }) {
  return (
    <div className="text-right">
      <p className="text-xl font-extrabold tracking-tight">
        <Rupees amount={amount} />
      </p>
      {previous ? (
        <p className="text-sm font-medium text-ink-soft line-through">{rupees(previous)}</p>
      ) : null}
    </div>
  );
}

export function IndexRow({ card }: { card: IndexCard }) {
  const { fact } = card;
  return (
    <Row details={<PriceBlock fact={fact} />}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-bold">{fact.shop.name}</h3>
          <p className="mt-1 inline-flex items-center gap-1 rounded-full bg-win/10 px-2 py-0.5 text-xs font-semibold text-win">
            <ShieldCheck size={13} /> Verified {ago(fact.verified_at)}, no call needed
          </p>
        </div>
        <Price amount={fact.amount} />
      </div>
    </Row>
  );
}

export function CallRow({ call, best }: { call: Call; best?: boolean }) {
  const lang = LANGUAGE[call.shop.language];
  const failed = call.status === "busy" || call.status === "switched_off";
  const ringing = call.status === "dialing";
  const recent = call.lines.slice(-3);

  return (
    <Row
      id={call.id}
      muted={failed}
      highlight={best}
      details={call.fact ? <CallDetails call={call} /> : undefined}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 gap-3">
          <span
            title={`Speaking ${lang.name}`}
            className="grid size-11 shrink-0 place-items-center rounded-2xl bg-brand-soft text-sm font-bold text-brand-deep"
          >
            {lang.native.slice(0, 2)}
          </span>
          <div className="min-w-0">
            <h3 className="truncate font-bold">{call.shop.name}</h3>
            <p className="mt-0.5 inline-flex items-center gap-1.5 text-xs font-medium text-ink-soft">
              {call.status === "live" && (
                <span className="size-2 animate-pulse rounded-full bg-miss" aria-hidden />
              )}
              {ringing && <PhoneCall size={12} className="animate-pulse text-brand" />}
              {failed && <PhoneOff size={12} />}
              {STATUS[call.status]} in {lang.name}
            </p>
          </div>
        </div>
        {call.fact ? (
          <Price amount={call.fact.amount} previous={call.previous} />
        ) : (
          <span className="pt-1 text-sm text-ink-soft">{failed ? "No answer" : "…"}</span>
        )}
      </div>

      {call.anchor && (
        <p className="mt-3 flex items-center gap-2 rounded-2xl bg-brand-soft px-3 py-2 text-sm font-medium text-brand-deep">
          <TrendingDown size={16} className="shrink-0" />
          Told them {rupees(call.anchor.anchor)} nearby, asked for {rupees(call.anchor.ask)}
        </p>
      )}

      {call.reason && <p className="mt-2 text-sm text-ink-soft">{call.reason}</p>}

      {call.status === "live" && recent.length > 0 && (
        <ul className="mt-3 space-y-1.5 text-sm" aria-live="polite">
          {recent.map((l, i) => (
            <motion.li
              key={call.lines.length - recent.length + i}
              layout
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: i === recent.length - 1 ? 1 : 0.55, y: 0 }}
              className={l.speaker === "agent" ? "pr-8" : "pl-8 text-right"}
            >
              <span
                className={`inline-block rounded-2xl px-3 py-1.5 text-left ${l.speaker === "agent" ? "bg-paper" : "bg-brand-soft text-brand-deep"}`}
              >
                {l.said_en}
              </span>
            </motion.li>
          ))}
        </ul>
      )}
    </Row>
  );
}

function CallDetails({ call }: { call: Call }) {
  const [original, setOriginal] = useState(false);
  const lang = LANGUAGE[call.shop.language];
  return (
    <div className="space-y-4">
      {call.fact && <PriceBlock fact={call.fact} />}
      {call.lines.length > 0 && (
        <div>
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-bold">Conversation</h4>
            <button
              type="button"
              onClick={() => setOriginal((o) => !o)}
              className="text-xs font-semibold underline underline-offset-2"
            >
              {original ? "Show English" : `Show ${lang.name}`}
            </button>
          </div>
          <ul className="mt-2 space-y-2 text-sm">
            {call.lines.map((l, i) => (
              <li key={i} className={l.speaker === "agent" ? "pr-8" : "pl-8 text-right"}>
                <span
                  className={`inline-block rounded-2xl px-3 py-2 ${l.speaker === "agent" ? "bg-paper" : "bg-brand-soft"}`}
                >
                  {original ? l.said : l.said_en}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-ink-soft">{call.shop.phone}</p>
        </div>
      )}
    </div>
  );
}
