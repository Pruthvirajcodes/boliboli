import { useLiveQuery } from "@tanstack/react-db";
import { Mic, Phone } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "wouter";
import { CallRow, IndexRow } from "../components/Cards";
import { ClipButton } from "../components/ClipButton";
import { RequestTitle } from "../components/RequestTitle";
import { Rupees } from "../components/Rupees";
import { TopBar } from "../components/TopBar";
import { streamSearch } from "../lib/api";
import { getPast, savePast } from "../lib/history";
import { pulseFrom, setActive } from "../lib/pulse";
import { recallSearch } from "../lib/recent";
import { applyEvent, calls, clearResults, indexHits } from "../lib/store";
import type { Fact } from "../lib/types";

export function Search({ id }: { id: string }) {
  const intent = useMemo(() => recallSearch(id) ?? getPast(id)?.intent ?? null, [id]);
  const [done, setDone] = useState(false);
  const [lost, setLost] = useState(false);
  const [dropped, setDropped] = useState(false);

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
      () => {
        setDropped(true);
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
  const nameOf = (callId: string) => callCards.find((c) => c.id === callId)?.shop.name;

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-5 pt-[env(safe-area-inset-top)] pb-10">
      <TopBar back />

      <div className="mt-2">
        {intent ? <RequestTitle intent={intent} /> : <h1 className="text-xl font-bold">Prices</h1>}
      </div>

      {dropped && (
        <p role="alert" className="mt-4 text-sm font-semibold">
          Lost the connection to boliboli, so the calls may have stopped. Ask again to retry.
        </p>
      )}

      {lost ? (
        <p className="mt-6 text-ink-soft">This search has ended. Ask again for fresh prices.</p>
      ) : (
        <>
          <section aria-live="polite" className="mt-6">
            {best ? (
              <>
                <p className="text-sm text-ink-soft">{done ? "Best price" : "Best so far"}</p>
                <p className="mt-1 text-[3.25rem] leading-none font-extrabold tracking-[-0.04em]">
                  <Rupees amount={best.amount} />
                </p>
                <p className="mt-2 font-medium">{best.shop.name}</p>
                <div className="mt-4 flex items-center gap-2">
                  <ClipButton src={best.clip_url} label={`${best.shop.name} quote`} />
                  {done && (
                    <a
                      href={`tel:${best.shop.phone.replace(/\s/g, "")}`}
                      className="inline-flex h-11 items-center gap-2 rounded-full bg-ink px-5 text-sm font-semibold text-white transition active:scale-95"
                    >
                      <Phone size={16} /> Call shop
                    </a>
                  )}
                </div>
              </>
            ) : (
              <p className="text-lg font-semibold">
                {done
                  ? "No shop gave a price"
                  : callCards.length
                    ? `Calling ${callCards.length} shop${callCards.length === 1 ? "" : "s"}`
                    : "Checking past answers"}
                {!done && <Dots />}
              </p>
            )}
          </section>

          <ul className="mt-7 space-y-2">
            {hits.map((h) => (
              <IndexRow key={h.id} card={h} best={best?.shop.id === h.fact.shop.id} />
            ))}
            {callCards.map((c) => (
              <CallRow
                key={c.id}
                call={c}
                best={best?.shop.id === c.shop.id}
                anchorFrom={c.anchor ? nameOf(c.anchor.from) : undefined}
              />
            ))}
          </ul>
        </>
      )}

      {(done || lost) && (
        <div className="mt-8 flex justify-center">
          <Link
            href="/"
            aria-label="Ask something else"
            className="mic-disc grid size-16 place-items-center rounded-full text-white transition active:scale-95"
          >
            <Mic size={26} strokeWidth={2.25} />
          </Link>
        </div>
      )}
    </div>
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
