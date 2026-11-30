import { ArrowUp, Keyboard, Mic, Square, X } from "lucide-react";
import { useCallback, useState } from "react";
import { api, ApiError, KEYS_NOT_SET, keysMissing, tooBusy } from "../lib/api";
import { useSpeech } from "../lib/speech";

function Bars() {
  return (
    <span className="bars" aria-hidden>
      <i />
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}

/**
 * The bottom of a thread. Speak or type to carry the same conversation on: answer the
 * master's questions, ask for other shops, follow up. While a turn runs, the mic
 * gives way to a pill that says what is happening.
 */
export function Composer({
  threadId,
  busy,
  waiting,
  status,
  server,
}: {
  threadId: string;
  busy: boolean;
  waiting: boolean;
  status: string;
  server: boolean;
}) {
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stop = useCallback(async () => {
    setStopping(true);
    try {
      await api.stopTurn(threadId);
    } catch {
      setStopping(false);
      setError("Couldn't stop it. Try again.");
    }
  }, [threadId]);

  const send = useCallback(
    async (text: string) => {
      setError(null);
      setStopping(false); // a new turn can be stopped again
      setSending(true);
      try {
        await api.postMessage(threadId, text);
        setTyped("");
        setTyping(false);
      } catch (e) {
        const code = e instanceof ApiError ? e.status : 0;
        setError(
          keysMissing(e)
            ? KEYS_NOT_SET
            : code === 409
              ? "Still working on your last message."
              : code === 404
                ? "This chat has ended. Start a new one."
                : (tooBusy(e) ?? "Couldn't send that. Try again."),
        );
      } finally {
        setSending(false);
      }
    },
    [threadId],
  );

  const speech = useSpeech(send, { server, onError: setError });
  const working = busy || sending;
  const hearing = speech.state === "hearing";

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-0 z-20 bg-gradient-to-b from-white/0 to-white to-40% px-[18px] pt-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] lg:right-80">
      <div className="pointer-events-auto mx-auto max-w-md">
        {error && (
          <p role="alert" className="mb-2 text-center text-[13px] font-medium text-miss">
            {error}
          </p>
        )}
        {!working && !speech.listening && !hearing && waiting && !typing && (
          <p className="mb-2 text-center font-mono text-xs text-brand">{status}</p>
        )}
        <div className="relative flex h-16 items-center justify-center">
          {working || hearing ? (
            <div
              role="status"
              aria-live="polite"
              className="flex h-12 w-full items-center gap-3 rounded-full border border-line bg-white px-[18px] text-sm font-medium text-ink-soft shadow-[0_10px_30px_-22px_rgb(10_13_20/0.5)]"
            >
              <span className="text-brand">
                <Bars />
              </span>
              <span className="min-w-0 flex-1 truncate">
                {hearing
                  ? "Writing it down…"
                  : stopping && busy
                    ? "Stopping, hanging up…"
                    : sending && !busy
                      ? "Sending…"
                      : status}
              </span>
              {busy && !hearing && (
                <button
                  type="button"
                  onClick={() => void stop()}
                  disabled={stopping}
                  aria-label="Stop the calls"
                  className="-mr-2 shrink-0 rounded-full px-3 py-1.5 text-[13px] font-semibold text-miss hover:bg-paper disabled:opacity-40"
                >
                  Stop
                </button>
              )}
            </div>
          ) : speech.listening ? (
            <button
              type="button"
              onClick={speech.stop}
              aria-label="Stop listening"
              data-mic
              className="flex h-16 w-[230px] items-center justify-center gap-3 rounded-full bg-brand text-sm font-medium text-white shadow-[0_14px_30px_-14px_rgb(47_102_246/0.9)]"
            >
              <Bars />
              {speech.partial ? (
                <span className="max-w-[130px] truncate">{speech.partial}</span>
              ) : (
                "Listening…"
              )}
              <Square size={14} fill="currentColor" strokeWidth={0} />
            </button>
          ) : typing ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (typed.trim()) void send(typed.trim());
              }}
              className="flex h-14 w-full items-center gap-1 rounded-2xl border border-[#c9d6fb] bg-white pr-2 pl-[18px]"
            >
              <input
                autoFocus
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                placeholder={
                  waiting ? "Type your answer" : "Try other shops, or ask something else"
                }
                aria-label="Type a message"
                enterKeyHint="send"
                className="min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-ink-faint"
              />
              <button
                type="button"
                onClick={() => setTyping(false)}
                aria-label="Close keyboard"
                className="grid size-10 place-items-center rounded-xl text-ink-soft"
              >
                <X size={18} />
              </button>
              <button
                type="submit"
                aria-label="Send"
                disabled={!typed.trim()}
                className="grid size-10 place-items-center rounded-xl bg-brand text-white disabled:bg-brand-mid"
              >
                <ArrowUp size={18} strokeWidth={2.5} />
              </button>
            </form>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  if (speech.supported) speech.start();
                  else setTyping(true);
                }}
                aria-label={waiting ? "Speak your answer" : "Speak to continue this chat"}
                data-mic
                className="grid size-16 place-items-center rounded-full bg-brand text-white shadow-[0_14px_30px_-14px_rgb(47_102_246/0.9)] transition active:scale-95"
              >
                <Mic size={24} />
              </button>
              <button
                type="button"
                onClick={() => setTyping(true)}
                aria-label="Type instead"
                className="absolute right-0 grid size-11 place-items-center rounded-full border border-line bg-white text-ink-soft hover:text-brand"
              >
                <Keyboard size={20} />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
