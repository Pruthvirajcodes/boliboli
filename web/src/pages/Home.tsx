import { ArrowUp, Keyboard, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "wouter";
import { AskAnything } from "../components/AskAnything";
import { CallMode } from "../components/CallMode";
import { MicButton } from "../components/MicButton";
import { TopBar } from "../components/TopBar";
import { track } from "../lib/analytics";
import { rememberedMode, rememberMode } from "../lib/callMode";
import { api, KEYS_NOT_SET, keysMissing, tooBusy } from "../lib/api";
import { pulseFrom, setActive } from "../lib/pulse";
import { useSpeech } from "../lib/speech";

const EXAMPLES = [
  "Single room PG in Koramangala under 14k with food",
  "Dolo 650, two strips, near Indiranagar",
];
const CANCEL_WINDOW_MS = 3000;

export function Home() {
  const [, navigate] = useLocation();
  const [request, setRequest] = useState<string | null>(null); // heard; calls go out after the cancel window
  const [replay, setReplay] = useState<string | null>(null); // an example being "spoken"
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [example, setExample] = useState(0);
  const [server, setServer] = useState(false); // the API can transcribe (Sarvam)
  const [realAllowed, setRealAllowed] = useState(false); // visitors may switch on real calls
  const [testNumbers, setTestNumbers] = useState(0);
  const [real, setReal] = useState(rememberedMode);
  const timers = useRef<number[]>([]);

  useEffect(() => {
    api.health().then(
      (h) => {
        setServer(h.transcribe ?? false);
        setRealAllowed(h.real_calls ?? false);
        setTestNumbers(h.test_numbers ?? 0);
      },
      () => setServer(false),
    );
  }, []);

  const understand = useCallback((text: string) => {
    setError(null);
    setTyping(false);
    setReplay(null);
    pulseFrom(null, 1.2);
    setRequest(text);
  }, []);

  /** Plays words back as if they were being spoken, then reads them as the request. */
  const playBack = useCallback(
    (text: string) => {
      const words = text.split(" ");
      setReplay("");
      words.forEach((_, i) => {
        timers.current.push(
          window.setTimeout(() => setReplay(words.slice(0, i + 1).join(" ")), 250 + i * 130),
        );
      });
      timers.current.push(
        window.setTimeout(() => understand(text), 250 + words.length * 130 + 500),
      );
    },
    [understand],
  );

  // Sarvam's text arrives all at once, so it's played back; the browser's arrives live.
  const speech = useSpeech(server ? playBack : understand, { server, onError: setError });
  const listening = speech.state !== "idle" || replay !== null;
  const live =
    speech.state === "listening"
      ? speech.partial
      : speech.state === "hearing"
        ? ""
        : (replay ?? "");

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  const realCalls = realAllowed && real;
  const switchMode = (on: boolean) => {
    track(on ? "real_calls_on" : "real_calls_off");
    setReal(on);
    rememberMode(on);
  };

  // The dot field is on only while something is happening.
  useEffect(() => {
    setActive("home", listening || request !== null);
    return () => setActive("home", false);
  }, [listening, request]);

  useEffect(() => {
    if (listening || request) return;
    const t = setInterval(() => setExample((i) => (i + 1) % EXAMPLES.length), 5200);
    return () => clearInterval(t);
  }, [listening, request]);

  // Once the request is heard, the chat starts after a short window to cancel.
  useEffect(() => {
    if (!request) return;
    const t = setTimeout(async () => {
      try {
        const { thread_id } = await api.createThread(request, realCalls);
        track("request_sent", { real: realCalls, text: request });
        navigate(`/t/${thread_id}`);
      } catch (e) {
        setError(
          keysMissing(e)
            ? KEYS_NOT_SET
            : (tooBusy(e) ?? "Couldn't reach boliboli. Check the API is running, then try again."),
        );
        setRequest(null);
      }
    }, CANCEL_WINDOW_MS);
    return () => clearTimeout(t);
  }, [request, navigate, realCalls]);

  const onMic = speech.listening
    ? speech.stop
    : speech.state === "hearing"
      ? () => {}
      : speech.supported
        ? () => {
            setError(null);
            speech.start();
          }
        : () => playBack(EXAMPLES[example]);

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-5 pt-[env(safe-area-inset-top)] pb-[max(2.5rem,env(safe-area-inset-bottom))]">
      <TopBar />

      <main
        className={`flex flex-1 flex-col ${request ? "justify-start" : "items-center justify-center text-center"}`}
      >
        <AnimatePresence mode="wait" initial={false}>
          {request ? (
            <motion.div
              key="request"
              initial={{ opacity: 0, y: 60, filter: "blur(8px)" }}
              animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
              className="mt-2 flex flex-1 flex-col"
            >
              <p className="font-mono text-xs text-ink-faint">You</p>
              <h1 className="mt-1 text-left text-[22px] leading-snug font-medium tracking-[-0.015em] text-balance">
                {request}
              </h1>
              <div className="flex flex-1 flex-col items-center justify-center gap-5">
                <Countdown ms={CANCEL_WINDOW_MS} />
                <div className="text-center">
                  <p className="text-lg font-semibold">Calling shops for you</p>
                  {realAllowed && (
                    <p className="mt-1 text-sm text-ink-soft">
                      {realCalls ? "Real shops from Google Maps" : "Test numbers only"}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setRequest(null)}
                  className="glass h-11 rounded-full px-6 text-sm font-semibold"
                >
                  Cancel
                </button>
              </div>
            </motion.div>
          ) : listening ? (
            <motion.p
              key="live"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0, y: -40, filter: "blur(8px)" }}
              transition={{ duration: 0.3 }}
              aria-live="polite"
              className="flex flex-wrap justify-center gap-x-[0.3em] font-display text-[2.4rem] leading-[1.12] font-semibold"
            >
              {live ? (
                live.split(" ").map((word, i) => (
                  <motion.span
                    key={i}
                    initial={{ opacity: 0, y: 10, filter: "blur(6px)" }}
                    animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                    transition={{ duration: 0.35 }}
                  >
                    {word}
                  </motion.span>
                ))
              ) : (
                <span className="text-ink-soft">
                  {speech.state === "hearing" ? "Writing it down…" : "Listening…"}
                </span>
              )}
            </motion.p>
          ) : (
            <motion.div
              key="ask"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="w-full"
            >
              <AskAnything />
              <p className="mt-5 text-base text-ink-soft">We call the shops for you.</p>
            </motion.div>
          )}
        </AnimatePresence>

        {error && (
          <p role="alert" className="mt-6 max-w-[20rem] text-sm font-semibold">
            {error}
          </p>
        )}
      </main>

      {realAllowed && !request && (
        <CallMode real={real} testNumbers={testNumbers} onChange={switchMode} />
      )}

      {!request && (
        <footer className="relative flex items-center justify-center pt-6">
          <MicButton listening={speech.listening} onClick={onMic} />
          {!listening && (
            <button
              type="button"
              onClick={() => setTyping(true)}
              aria-label="Type instead"
              className="glass absolute right-0 grid size-12 place-items-center rounded-2xl active:scale-95 transition"
            >
              <Keyboard size={22} />
            </button>
          )}
        </footer>
      )}

      <AnimatePresence>
        {typing && (
          <motion.form
            key="type"
            initial={{ y: 24, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 24, opacity: 0 }}
            transition={{ type: "spring", stiffness: 420, damping: 34 }}
            onSubmit={(e) => {
              e.preventDefault();
              if (typed.trim()) understand(typed.trim());
            }}
            className="fixed inset-x-0 bottom-0 z-20 mx-auto flex max-w-md lg:right-80 items-center gap-2 px-4 pb-[max(1rem,env(safe-area-inset-bottom))]"
          >
            <div className="flex h-14 flex-1 items-center rounded-full bg-white pr-1.5 pl-5 shadow-[0_12px_40px_-12px_rgb(20_27_61/0.35)] ring-1 ring-line">
              <input
                autoFocus
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                placeholder="Single room PG in Koramangala under 14k"
                aria-label="Type your request"
                enterKeyHint="go"
                className="min-w-0 flex-1 bg-transparent text-base outline-none"
              />
              <button
                type="submit"
                aria-label="Ask"
                disabled={!typed.trim()}
                className="grid size-11 place-items-center rounded-full bg-brand text-white disabled:bg-brand-mid"
              >
                <ArrowUp size={20} strokeWidth={2.5} />
              </button>
            </div>
            <button
              type="button"
              onClick={() => setTyping(false)}
              aria-label="Close keyboard"
              className="grid size-14 place-items-center rounded-full bg-white text-ink-soft ring-1 ring-line"
            >
              <X size={20} />
            </button>
          </motion.form>
        )}
      </AnimatePresence>
    </div>
  );
}

/** A ring that fills over the cancel window. */
function Countdown({ ms }: { ms: number }) {
  return (
    <svg viewBox="0 0 64 64" className="size-20 -rotate-90" aria-hidden>
      <circle cx="32" cy="32" r="28" fill="none" stroke="var(--color-brand-soft)" strokeWidth="5" />
      <motion.circle
        cx="32"
        cy="32"
        r="28"
        fill="none"
        stroke="var(--color-brand)"
        strokeWidth="5"
        strokeLinecap="round"
        pathLength={1}
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: ms / 1000, ease: "linear" }}
      />
    </svg>
  );
}
