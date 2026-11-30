import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "wouter";
import { Composer } from "../components/Composer";
import { Entries } from "../components/Entries";
import { TopBar } from "../components/TopBar";
import { api, streamThread } from "../lib/api";
import { getPast, savePast } from "../lib/history";
import { viewOf } from "../lib/thread";
import type { ThreadEvent } from "../lib/types";

type Stamped = { event: ThreadEvent; at: number };

/** One conversation: everything said and every call made, on one spine. */
export function Thread({ id }: { id: string }) {
  const [stamped, setStamped] = useState<Stamped[]>([]);
  const [ended, setEnded] = useState(false); // the server no longer has this chat
  const [dropped, setDropped] = useState(false);
  const [original, setOriginal] = useState(false);
  const [server, setServer] = useState(false); // the API can transcribe (Sarvam)
  const stick = useRef(true);

  useEffect(() => {
    api.health().then(
      (h) => setServer(h.transcribe ?? false),
      () => setServer(false),
    );
  }, []);

  useEffect(() => {
    let alive = true; // the page is keyed by thread id, so its state starts empty
    const close = streamThread(
      id,
      (event) => alive && setStamped((all) => [...all, { event, at: Date.now() }]),
      () => {
        // The server has forgotten this chat: show the copy kept on this device.
        if (!alive) return;
        setStamped((getPast(id)?.events ?? []).map((event) => ({ event, at: 0 })));
        setEnded(true);
      },
      () => alive && setDropped(true),
    );
    return () => {
      alive = false;
      close();
    };
  }, [id]);

  const events = useMemo(() => stamped.map((s) => s.event), [stamped]);
  const view = useMemo(
    () =>
      viewOf(
        events,
        stamped.map((s) => s.at),
      ),
    [events, stamped],
  );

  // Keep a copy on this device each time a turn finishes.
  useEffect(() => {
    const last = events.at(-1);
    if (ended || last?.type !== "done") return;
    const first = events.find((e) => e.type === "user");
    savePast({
      id,
      at: new Date().toISOString(),
      title: view.title ?? (first?.type === "user" ? first.text.slice(0, 80) : "Chat"),
      lead: view.lead,
      events,
    });
  }, [events, ended, id, view.title, view.lead]);

  // Follow the newest entry, unless the reader has scrolled up to look at something.
  useEffect(() => {
    const onScroll = () => {
      stick.current = innerHeight + scrollY >= document.documentElement.scrollHeight - 160;
    };
    addEventListener("scroll", onScroll, { passive: true });
    return () => removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => {
    if (stick.current) {
      scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
    }
  }, [stamped]);

  return (
    <div className="min-h-dvh bg-white">
      <div className="sticky top-0 z-10 bg-gradient-to-b from-white from-70% to-white/0">
        <div className="mx-auto max-w-md px-[18px] pt-[env(safe-area-inset-top)]">
          <TopBar thread={{ original, onOriginal: setOriginal }} />
        </div>
      </div>

      <main className="mx-auto max-w-md pt-2 pr-[18px] pb-44">
        {view.entries.length > 0 ? (
          <Entries entries={view.entries} original={original} />
        ) : ended ? null : (
          <p className="pl-[18px] font-mono text-xs text-ink-faint">Opening the chat…</p>
        )}

        {ended && (
          <p className="mt-2 pl-[46px] text-sm text-ink-soft">
            This chat has ended.{" "}
            <Link href="/" className="font-medium text-brand underline underline-offset-2">
              Start a new one.
            </Link>
          </p>
        )}
        {dropped && !ended && (
          <p role="alert" className="mt-2 pl-[46px] text-sm font-medium text-miss">
            Lost the connection to boliboli
            {view.busy ? ", so the calls may have stopped" : ""}. Reload to reconnect.
          </p>
        )}
      </main>

      {!ended && (
        <Composer
          threadId={id}
          busy={view.busy && !dropped}
          waiting={view.waiting}
          status={view.status}
          server={server}
        />
      )}
    </div>
  );
}
