import { ChevronDown } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { ago, rupees } from "../lib/format";
import type { CallCard as Call, IndexCard } from "../lib/store";
import type { Fact } from "../lib/types";
import { ClipButton } from "./ClipButton";
import { Rupees } from "./Rupees";

// The server sends whole turns, one at a time: each line arrives as soon as it's
// heard, then again with its English. While a call is connected its row shows the
// last few lines as they come; afterwards it shows one line and opens to the rest.

function Row({
  id,
  name,
  amount,
  previous,
  muted,
  best,
  children,
  live,
  details,
}: {
  id?: string;
  name: string;
  amount?: number;
  previous?: number | null;
  muted?: boolean;
  best?: boolean;
  children?: React.ReactNode;
  live?: React.ReactNode; // shown under the row, outside its button
  details?: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <motion.li
      data-call={id}
      layout="position"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: muted ? 0.5 : 1, y: 0 }}
      className={`rounded-2xl bg-white ring-1 ${best ? "ring-2 ring-brand" : "ring-line"}`}
    >
      <button
        type="button"
        disabled={!details}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={details ? open : undefined}
        className="block w-full px-4 py-3.5 text-left disabled:cursor-default"
      >
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="truncate font-semibold">{name}</h3>
          <div className="flex shrink-0 items-baseline gap-2">
            {previous ? (
              <span className="text-sm text-ink-soft line-through">{rupees(previous)}</span>
            ) : null}
            {amount !== undefined && <Rupees amount={amount} className="text-lg font-bold" />}
            {details && (
              <ChevronDown
                size={16}
                className={`self-center text-ink-soft transition ${open ? "rotate-180" : ""}`}
              />
            )}
          </div>
        </div>
        {children}
      </button>
      {live && <div className="px-4 pb-3.5">{live}</div>}
      <AnimatePresence initial={false}>
        {open && details && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden"
          >
            <div className="border-t border-line px-4 py-3.5">{details}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.li>
  );
}

/** Extra costs the shop mentioned, and the clip of them saying the price. */
function Proof({ fact }: { fact: Fact }) {
  const costs = fact.costs ?? [];
  return (
    <div className="space-y-3">
      {costs.length > 0 && (
        <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
          {costs.map((c) => (
            <div key={c.label} className="contents">
              <dt className="text-ink-soft">{c.label}</dt>
              <dd className="text-right font-medium">
                {c.amount ? rupees(c.amount) : (c.note ?? "Included")}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <ClipButton src={fact.clip_url} label={`${fact.shop.name} quote`} />
    </div>
  );
}

export function IndexRow({ card, best }: { card: IndexCard; best?: boolean }) {
  const { fact } = card;
  return (
    <Row name={fact.shop.name} amount={fact.amount} best={best} details={<Proof fact={fact} />}>
      <p className="mt-0.5 text-sm text-ink-soft">Verified {ago(fact.verified_at)}</p>
    </Row>
  );
}

export function CallRow({
  call,
  best,
  anchorFrom,
}: {
  call: Call;
  best?: boolean;
  anchorFrom?: string;
}) {
  const failed = call.status === "busy" || call.status === "switched_off";
  const last = call.lines.at(-1);
  const ongoing = call.status === "dialing" || call.status === "live";

  // One line of status, in the order we can know things.
  const status =
    call.status === "dialing"
      ? "Calling…"
      : call.status === "live"
        ? last
          ? null // the live transcript shows instead
          : "Connected"
        : failed
          ? (call.reason ?? "No answer")
          : call.fact
            ? null
            : (call.reason ?? "No price given");

  return (
    <Row
      id={call.id}
      name={call.shop.name}
      amount={call.fact?.amount}
      previous={call.previous}
      muted={failed}
      best={best}
      live={
        call.status === "live" && last ? <LiveTranscript lines={call.lines.slice(-4)} /> : undefined
      }
      details={
        call.lines.length > 0 && call.status !== "live" ? <Details call={call} /> : undefined
      }
    >
      {status && (
        <p aria-live="polite" className="mt-0.5 line-clamp-2 text-sm text-ink-soft">
          {status}
        </p>
      )}

      {call.anchor && (ongoing || call.previous) && (
        <p className="mt-1 text-sm font-medium text-brand">
          Told them {anchorFrom ?? "another shop"} said {rupees(call.anchor.anchor)}
        </p>
      )}
    </Row>
  );
}

/** The newest lines of a connected call, newest at the bottom. */
function LiveTranscript({ lines }: { lines: Call["lines"] }) {
  return (
    <ul aria-live="polite" className="space-y-1.5 text-sm">
      {lines.map((l, i) => (
        <motion.li
          key={l.n ?? `${i}-${l.said}`}
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: i === lines.length - 1 ? 1 : 0.6, y: 0 }}
          className="flex gap-2"
        >
          <span className="w-9 shrink-0 text-xs leading-5 font-semibold text-ink-soft">
            {l.speaker === "agent" ? "Us" : "Shop"}
          </span>
          <span className="min-w-0">
            <span className={l.speaker === "vendor" ? "font-medium" : ""}>{l.said}</span>
            {l.said_en !== l.said && <span className="block text-ink-soft">{l.said_en}</span>}
          </span>
        </motion.li>
      ))}
    </ul>
  );
}

function Details({ call }: { call: Call }) {
  return (
    <div className="space-y-4">
      {call.fact && <Proof fact={call.fact} />}
      <ul className="space-y-2.5 text-sm">
        {call.lines.map((l, i) => (
          <li key={i} className="flex gap-2">
            <span className="w-9 shrink-0 text-xs leading-5 font-semibold text-ink-soft">
              {l.speaker === "agent" ? "Us" : "Shop"}
            </span>
            <span className="min-w-0">
              <span className={l.speaker === "vendor" ? "font-medium" : ""}>{l.said}</span>
              {l.said_en !== l.said && <span className="block text-ink-soft">{l.said_en}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
