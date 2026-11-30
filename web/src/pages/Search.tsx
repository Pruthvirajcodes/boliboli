import { useLiveQuery } from "@tanstack/react-db";
import { Mic } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "wouter";
import { CallRow, IndexRow } from "../components/Cards";
import { ClipButton } from "../components/ClipButton";
import { RequestTitle } from "../components/RequestTitle";
import { Rupees } from "../components/Rupees";
import { TopBar } from "../components/TopBar";
import { streamSearch } from "../lib/api";
import { rupees } from "../lib/format";
import { getPast, savePast } from "../lib/history";
import { pulseFrom, setActive } from "../lib/pulse";
import { recallSearch } from "../lib/recent";
import { applyEvent, calls, clearResults, indexHits } from "../lib/store";
import type { Fact } from "../lib/types";

export function Search({ id }: { id: string }) {
  const intent = useMemo(() => recallSearch(id) ?? getPast(id)?.intent ?? null, [id]);
  const [done, setDone] = useState(false);
  const [lost, setLost] = useState(false);

  const { data: callCards } = useLiveQuery((q) => q.from({ c: calls }).orderBy(({ c }) => c.order));
  const { data: hits } = useLiveQuery((q) => q.from({ h: indexHits }).orderBy(({ h }) => h.order));

  useEffect(() => {
    clearResults();
    return streamSearch(
      id,
      (event) => {
        applyEvent(event);
        if (event.type === "line" || event.type === "quote" || event.type === "anchor") {
          const strength = event.type === "line" ? 0.7 : 1.2;
          requestAnimationFrame(() =>
            pulseFrom(document.querySelector(`[data-call="${event.call_id}"]`), strength),
          );
        }
        if (event.type === "done") setDone(true);
      },
      () => {
        // The server no longer has this search: show the copy kept on this device.
        const past = getPast(id);
        if (!past) return setLost(true);
        past.hits.forEach((h) => indexHits.insert(h));
        past.calls.forEach((c) => calls.insert(c));
        setDone(true);
      },
    );
  }, [id]);

  // The dot field runs while calls are in progress.
  useEffect(() => {
    setActive("search", !done && !lost);
    return () => setActive("search", false);
  }, [done, lost]);

  const saveOnce = useRef(false);
  useEffect(() => {
    if (!done || !intent || saveOnce.current || getPast(id)) return;
    saveOnce.current = true;
    const all = [...hits.map((h) => h.fact), ...callCards.flatMap((c) => (c.fact ? [c.fact] : []))];
    const top = all.sort((a, b) => a.amount - b.amount)[0];
    savePast({
      id,
      at: new Date().toISOString(),
      intent,
      best: top ? { amount: top.amount, shop: top.shop.name } : null,
      calls: callCards,
      hits,
    });
  }, [done, intent, id, hits, callCards]);

  const facts: Fact[] = [
    ...hits.map((h) => h.fact),
    ...callCards.flatMap((c) => (c.fact ? [c.fact] : [])),
  ];
  const inBudget = facts.filter((f) => !intent?.budget || f.amount <= intent.budget);
  const best = [...(inBudget.length ? inBudget : facts)].sort((a, b) => a.amount - b.amount)[0];
  const saved = callCards.reduce(
    (sum, c) => sum + (c.previous && c.fact ? c.previous - c.fact.amount : 0),
    0,
  );
  const reached = callCards.filter((c) => c.status === "live" || c.status === "done").length;

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-5 pt-[env(safe-area-inset-top)] pb-32">
      <TopBar back />

      <div className="mt-2">
        {intent ? (
          <RequestTitle intent={intent} />
        ) : (
          <h1 className="text-[1.6rem] font-extrabold">Shop prices</h1>
        )}
      </div>

      {lost ? (
        <section className="mt-6 rounded-[2rem] bg-white p-6 shadow-sm ring-1 ring-line">
          <h2 className="text-lg font-bold">This search has ended</h2>
          <p className="mt-1 text-sm text-ink-soft">
            Searches live until the server restarts. Ask again to get fresh prices.
          </p>
        </section>
      ) : (
        <>
          <AnimatePresence mode="wait" initial={false}>
            {done ? (
              <motion.div
                key="result"
                initial={{ opacity: 0, y: 24, scale: 0.97 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                transition={{ type: "spring", stiffness: 260, damping: 26 }}
              >
                <BestPanel best={best} done calling={callCards.length} />
                <dl className="glass mt-3 grid grid-cols-3 rounded-3xl py-4 text-center">
                  <Stat
                    label="Calls answered"
                    value={callCards.length ? `${reached}/${callCards.length}` : "None needed"}
                  />
                  <Stat label="From index" value={String(hits.length)} divided />
                  <Stat
                    label="Bargained off"
                    value={saved ? rupees(saved) : "—"}
                    divided
                    win={!!saved}
                  />
                </dl>
              </motion.div>
            ) : (
              <motion.div
                key="progress"
                exit={{ opacity: 0 }}
                aria-live="polite"
                className="glass mt-6 flex min-h-14 items-center justify-between gap-3 rounded-full px-5"
              >
                <span className="text-sm font-semibold">
                  {callCards.length
                    ? `Calling ${callCards.length} shop${callCards.length === 1 ? "" : "s"}`
                    : "Checking past answers"}
                  <Dots />
                </span>
                {best && (
                  <span className="text-sm">
                    Best so far <Rupees amount={best.amount} className="text-lg font-extrabold" />
                  </span>
                )}
              </motion.div>
            )}
          </AnimatePresence>

          <section className="mt-7 space-y-3" aria-label="Answers">
            <h2 className="px-1 text-sm font-bold text-ink-soft">
              {done ? "All answers" : "Live calls"}
            </h2>
            {hits.map((h) => (
              <IndexRow key={h.id} card={h} />
            ))}
            {callCards.map((c) => (
              <CallRow key={c.id} call={c} best={best?.shop.id === c.shop.id} />
            ))}
            {!hits.length && !callCards.length && (
              <p className="glass rounded-3xl p-5 text-sm">Checking the public index…</p>
            )}
          </section>
        </>
      )}

      {(done || lost) && (
        <div className="pointer-events-none fixed inset-x-0 bottom-0 flex justify-center lg:right-80 pb-[max(1.25rem,env(safe-area-inset-bottom))]">
          <Link
            href="/"
            className="pointer-events-auto inline-flex h-14 items-center gap-2.5 rounded-full bg-ink pr-6 pl-2 font-bold text-white shadow-[0_14px_30px_-10px_rgb(8_20_80/0.8)] active:scale-95 transition"
          >
            <span className="grid size-10 place-items-center rounded-full bg-white text-brand">
              <Mic size={20} strokeWidth={2.5} />
            </span>
            Ask something else
          </Link>
        </div>
      )}
    </div>
  );
}

function BestPanel({ best, done, calling }: { best?: Fact; done: boolean; calling: number }) {
  return (
    <section
      aria-live="polite"
      className="relative mt-6 overflow-hidden rounded-[2rem] bg-white px-6 pt-6 pb-5 shadow-[0_24px_50px_-28px_rgb(47_102_246/0.55)] ring-1 ring-line"
    >
      <div
        aria-hidden
        className="pointer-events-none absolute -top-16 -right-10 size-48 rounded-full bg-brand/15 blur-2xl"
      />
      <p className="relative text-sm font-bold text-brand">
        {best ? (done ? "Best price" : "Best price so far") : "Calling shops"}
      </p>
      <AnimatePresence mode="wait" initial={false}>
        {best ? (
          <motion.div
            key="best"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="relative"
          >
            <p className="mt-1 text-[3.75rem] leading-none font-extrabold tracking-[-0.045em]">
              <Rupees amount={best.amount} />
              <span className="ml-1 text-lg font-semibold tracking-normal text-ink-soft">/mo</span>
            </p>
            <p className="mt-2 font-semibold">
              {best.shop.name}, {best.shop.area}
            </p>
          </motion.div>
        ) : (
          <motion.p
            key="waiting"
            exit={{ opacity: 0 }}
            className="relative mt-1 text-[2.25rem] leading-tight font-extrabold tracking-[-0.03em]"
          >
            {calling ? `Asking ${calling} shops` : "Checking prices"}
            <Dots />
          </motion.p>
        )}
      </AnimatePresence>
      {best && (
        <div className="relative mt-5 flex items-center justify-between gap-3">
          <p className="text-sm text-ink-soft">“{best.said_en}”</p>
          <ClipButton src={best.clip_url} label={`${best.shop.name} quote`} />
        </div>
      )}
    </section>
  );
}

function Dots() {
  return (
    <span aria-hidden className="ml-1.5 inline-flex gap-1">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="inline-block size-1.5 rounded-full bg-current"
          animate={{ opacity: [0.2, 1, 0.2] }}
          transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.2 }}
        />
      ))}
    </span>
  );
}

function Stat({
  label,
  value,
  divided,
  win,
}: {
  label: string;
  value: string;
  divided?: boolean;
  win?: boolean;
}) {
  return (
    <div className={divided ? "border-l border-dashed border-line" : ""}>
      <dt className="text-xs font-medium text-ink-soft">{label}</dt>
      <dd className={`mt-1 text-lg font-extrabold tracking-tight ${win ? "text-win" : ""}`}>
        {value}
      </dd>
    </div>
  );
}
