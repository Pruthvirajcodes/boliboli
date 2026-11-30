import { useLiveQuery } from "@tanstack/react-db";
import { Mic, RotateCcw, Square } from "lucide-react";
import { motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { CallCardView, IndexHitCard } from "./components/Cards";
import { IntentChips } from "./components/IntentChips";
import { api, streamSearch } from "./lib/api";
import { rupees } from "./lib/format";
import { useSpeech } from "./lib/speech";
import { applyEvent, calls, clearResults, indexHits } from "./lib/store";
import type { Health, Intent } from "./lib/types";

const SAMPLE = "Single room PG in Koramangala under 14k with power backup";

type Phase = "idle" | "confirm" | "calling" | "done";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [heard, setHeard] = useState("");
  const [intent, setIntent] = useState<Intent | null>(null);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState<string | null>(null);
  const stop = useRef<(() => void) | null>(null);

  const { data: callCards } = useLiveQuery((q) => q.from({ c: calls }).orderBy(({ c }) => c.order));
  const { data: hits } = useLiveQuery((q) => q.from({ h: indexHits }).orderBy(({ h }) => h.order));

  useEffect(() => {
    api.health().then(setHealth, () => setError("Can't reach the BoliBoli API."));
    return () => stop.current?.();
  }, []);

  const understand = useCallback(async (text: string) => {
    setError(null);
    setHeard(text);
    try {
      setIntent(await api.intent(text));
      setPhase("confirm");
    } catch {
      setError("Couldn't understand that request. Try again.");
    }
  }, []);

  const speech = useSpeech(understand);

  const startCalls = useCallback(async () => {
    if (!intent) return;
    clearResults();
    setPhase("calling");
    try {
      const { search_id } = await api.search(intent);
      stop.current = streamSearch(search_id, (event) => {
        applyEvent(event);
        if (event.type === "done") setPhase("done");
      });
    } catch {
      setError("Couldn't start the calls. Try again.");
      setPhase("idle");
    }
  }, [intent]);

  const best = [...hits.map((h) => h.fact), ...callCards.flatMap((c) => (c.fact ? [c.fact] : []))]
    .filter((f) => !intent?.budget || f.amount <= intent.budget)
    .sort((a, b) => a.amount - b.amount)[0];

  return (
    <div className="mx-auto flex min-h-dvh max-w-lg flex-col px-4 pb-16 pt-[max(1rem,env(safe-area-inset-top))]">
      <header className="flex items-center justify-between py-2">
        <div className="flex items-center gap-2">
          <img src="/favicon.svg" alt="" className="size-8" />
          <span className="text-xl font-extrabold tracking-tight">boliboli</span>
        </div>
        {health?.mode === "sim" && (
          <button
            type="button"
            onClick={() => api.resetSim().then(() => clearResults())}
            className="inline-flex items-center gap-1.5 rounded-full bg-booth px-3 py-1 text-xs font-semibold"
            title="SIM mode: scripted shops, no keys or phone credits. Tap to reset the demo."
          >
            SIM mode <RotateCcw size={12} strokeWidth={3} />
          </button>
        )}
      </header>

      <section className="mt-6 flex flex-col items-center text-center">
        <h1 className="text-3xl font-bold leading-tight tracking-tight text-balance">
          {phase === "idle" ? "What do you need?" : heard}
        </h1>
        {phase === "idle" && (
          <p className="mt-2 text-ink-soft text-balance">
            Say it once, in Hinglish or English. We call the shops in their language.
          </p>
        )}

        {(phase === "idle" || phase === "done") && (
          <div className="mt-8 flex flex-col items-center gap-3">
            <motion.button
              type="button"
              whileTap={{ scale: 0.94 }}
              onClick={
                speech.listening
                  ? speech.stop
                  : speech.supported
                    ? speech.start
                    : () => understand(SAMPLE)
              }
              aria-label={speech.listening ? "Stop listening" : "Speak your request"}
              className="relative grid size-28 place-items-center rounded-full bg-booth text-ink shadow-[0_10px_30px_-10px_#d99a00]"
            >
              {speech.listening && (
                <motion.span
                  className="absolute inset-0 rounded-full border-4 border-booth"
                  animate={{ scale: [1, 1.35], opacity: [0.9, 0] }}
                  transition={{ duration: 1.2, repeat: Infinity }}
                />
              )}
              {speech.listening ? (
                <Square size={34} fill="currentColor" />
              ) : (
                <Mic size={42} strokeWidth={2.25} />
              )}
            </motion.button>
            <p className="min-h-6 text-sm text-ink-soft">
              {speech.listening ? speech.partial || "Listening…" : "Tap and speak"}
            </p>
          </div>
        )}
      </section>

      {phase === "idle" && (
        <form
          className="mt-6 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (typed.trim()) void understand(typed.trim());
          }}
        >
          <input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="Or type it"
            aria-label="Type your request"
            className="h-12 w-full rounded-full border-2 border-line bg-white px-5 focus:border-ink"
          />
          <button
            type="button"
            onClick={() => understand(SAMPLE)}
            className="w-full rounded-2xl border border-dashed border-ink/30 px-4 py-3 text-left text-sm"
          >
            <span className="text-ink-soft">Try </span>“{SAMPLE}”
          </button>
        </form>
      )}

      {phase === "confirm" && intent && (
        <div className="mt-6">
          <IntentChips
            intent={intent}
            onChange={setIntent}
            onConfirm={startCalls}
            onCancel={() => setPhase("idle")}
          />
        </div>
      )}

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-2xl bg-miss/10 px-4 py-3 text-sm font-medium text-miss"
        >
          {error}
        </p>
      )}

      {(phase === "calling" || phase === "done") && (
        <main className="mt-6 space-y-3">
          {best && (
            <motion.p
              layout
              className="rounded-2xl bg-ink px-4 py-3 text-sm text-booth"
              aria-live="polite"
            >
              Best so far: <strong className="text-base">{rupees(best.amount)}</strong> at{" "}
              {best.shop.name}
            </motion.p>
          )}
          {hits.map((h) => (
            <IndexHitCard key={h.id} card={h} />
          ))}
          {callCards.map((c) => (
            <CallCardView key={c.id} call={c} />
          ))}
          {phase === "done" && (
            <button
              type="button"
              onClick={() => {
                clearResults();
                setPhase("idle");
              }}
              className="w-full py-3 text-sm font-semibold underline underline-offset-4"
            >
              Ask something else
            </button>
          )}
        </main>
      )}
    </div>
  );
}
