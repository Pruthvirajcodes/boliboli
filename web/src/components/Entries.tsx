import { ChevronDown, Phone } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Fragment, useEffect, useState } from "react";
import { BASE } from "../lib/api";
import { ago, clock, LANGUAGE_NAME, outcomeLabel, prettyPhone, telLink } from "../lib/format";
import type { CallView, Entry, Line } from "../lib/thread";
import type { Answer, CachedResult, CallSummary, Chip, MasterSaid, Shop } from "../lib/types";

const META = "flex items-center gap-2 font-mono text-xs leading-5 text-ink-faint";
const STATUS = "font-mono text-xs leading-5";

/** The one thing worth a glance: a price reads as a number, anything else as a small tag. */
function ChipTag({ chip, muted }: { chip: Chip; muted?: boolean }) {
  if (chip.kind === "price") {
    return (
      <span
        className={`shrink-0 text-[15px] font-semibold tracking-[-0.01em] whitespace-nowrap tabular-nums ${muted ? "text-ink-faint" : ""}`}
      >
        {chip.label}
      </span>
    );
  }
  return (
    <span
      className={`shrink-0 rounded-md px-1.5 py-0.5 text-xs font-medium whitespace-nowrap ${muted ? "bg-paper text-ink-faint" : "bg-tint text-brand-deep"}`}
    >
      {chip.label}
    </span>
  );
}

/** The customer's words, with the terms the master picked out underlined. */
function Emphasised({ text, terms }: { text: string; terms: string[] }) {
  const found = terms.filter((t) => t.trim() && text.toLowerCase().includes(t.toLowerCase()));
  if (!found.length) return <>{text}</>;
  const escaped = found
    .sort((a, b) => b.length - a.length)
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const parts = text.split(new RegExp(`(${escaped.join("|")})`, "gi"));
  return (
    <>
      {parts.map((part, i) =>
        i % 2 ? (
          <b
            key={i}
            className="font-medium text-ink underline decoration-brand decoration-[1.5px] underline-offset-4"
          >
            {part}
          </b>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}

function YouEntry({ text, emphasis }: { text: string; emphasis: string[] }) {
  return (
    <section className="e" data-dot="you">
      <p className={META}>You</p>
      <p className="mt-0.5 text-[19px] leading-[1.38] font-medium tracking-[-0.015em] text-pretty text-ink-soft">
        <Emphasised text={text} terms={emphasis} />
      </p>
    </section>
  );
}

function MasterEntry({ said }: { said: MasterSaid }) {
  const questions = said.questions ?? [];
  if (said.kind === "thinking") {
    return (
      <section className="e" data-dot="plain">
        <p className="text-sm leading-5 text-ink-soft">{said.text}</p>
      </section>
    );
  }
  return (
    <section className="e" data-dot="master">
      <p className={META}>
        boliboli
        {said.kind === "question" && <span className="text-brand">needs your answer</span>}
      </p>
      {said.text && <p className="mt-0.5 text-[15px] leading-snug">{said.text}</p>}
      {questions.length > 0 && (
        <ol className="mt-1.5 space-y-1">
          {questions.map((q, i) => (
            <li key={q} className="flex gap-2 text-[15px] leading-snug">
              <span className="w-4 shrink-0 font-mono text-xs leading-[21px] text-brand">
                {i + 1}
              </span>
              {q}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function TranscriptLine({
  line,
  original,
  faded,
}: {
  line: Line;
  original: boolean;
  faded?: boolean;
}) {
  return (
    <p
      className={`grid flex-none grid-cols-[44px_1fr] text-sm leading-[1.42] transition-opacity ${faded ? "opacity-50" : ""} ${line.speaker === "agent" ? "text-ink-soft" : ""}`}
    >
      <span
        className={`font-mono text-[11px] leading-5 ${line.speaker === "agent" ? "text-brand" : "text-ink-faint"}`}
      >
        {line.speaker === "agent" ? "agent" : "shop"}
      </span>
      <span className="min-w-0">{original ? line.said : line.said_en}</span>
    </p>
  );
}

/** Seconds since a call connected, ticking while it is live. */
function useElapsed(since: number | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (since === null) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [since]);
  return since === null ? 0 : Math.max(0, (now - since) / 1000);
}

/** What opens under a call or a reused answer: details, the words, the recording, the number. */
function More({
  shop,
  summary,
  lines,
  original,
  recordingUrl,
}: {
  shop: Shop;
  summary: CallSummary | null;
  lines: Line[];
  original: boolean;
  recordingUrl: string | null;
}) {
  const details = summary?.details ?? [];
  return (
    <div className="mt-2.5 space-y-3 border-t border-line pt-3">
      {summary?.question && (
        <p className="text-sm">
          <span className="text-ink-soft">They asked: </span>
          {summary.question}
        </p>
      )}
      {details.length > 0 && (
        <ul className="space-y-0.5 text-sm text-ink-soft">
          {details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      )}
      {lines.length > 0 && (
        <div className="space-y-1.5">
          {lines.map((l, i) => (
            <TranscriptLine key={l.n ?? `i${i}`} line={l} original={original} />
          ))}
        </div>
      )}
      {recordingUrl && (
        <div>
          <p className="mb-1 font-mono text-[11px] text-ink-faint">Hear the call</p>
          <audio
            controls
            preload="none"
            src={recordingUrl.startsWith("/") ? BASE + recordingUrl : recordingUrl}
            className="h-9 w-full"
          />
        </div>
      )}
      {/* A test number is private: the server sends no phone for it */}
      {shop.phone && (
        <a
          href={telLink(shop.phone)}
          className="inline-flex h-9 items-center gap-2 rounded-[10px] border border-line px-3 text-[13px] font-medium"
        >
          <Phone size={14} className="text-brand" />
          Call <span className="num">{prettyPhone(shop.phone)}</span>
        </a>
      )}
    </div>
  );
}

function Head({
  shop,
  tag,
  chip,
  muted,
  open,
}: {
  shop: Shop;
  tag?: string;
  chip?: Chip | null;
  muted?: boolean;
  open: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <h3
        className={`flex min-w-0 items-baseline gap-2 text-base font-semibold tracking-[-0.015em] ${muted ? "text-ink-faint" : ""}`}
      >
        <span className="truncate">{shop.name}</span>
        <i lang={shop.language} className="shrink-0 text-sm font-medium text-brand not-italic">
          {LANGUAGE_NAME[shop.language]}
        </i>
        {tag && (
          <span className="shrink-0 font-mono text-[11px] font-normal text-ink-faint">{tag}</span>
        )}
      </h3>
      <span className="flex shrink-0 items-center gap-1.5">
        {chip && <ChipTag chip={chip} muted={muted} />}
        <ChevronDown
          size={15}
          className={`text-ink-faint transition ${open ? "rotate-180" : ""}`}
        />
      </span>
    </div>
  );
}

function CallEntry({ call, original }: { call: CallView; original: boolean }) {
  const [open, setOpen] = useState(false);
  const elapsed = useElapsed(call.state === "oncall" ? call.connectedAt : null);
  const answered = call.outcome === null || call.outcome === "answered";
  const length = call.seconds ? ` · ${clock(call.seconds)}` : "";
  const status =
    call.state === "ringing"
      ? "ringing…"
      : call.state === "oncall"
        ? `on call · ${clock(elapsed)}`
        : answered
          ? `ended${length}`
          : `${outcomeLabel(call.outcome ?? "failed", call.summary).toLowerCase()}${length}`;
  const muted = call.state === "ended" && !answered && call.outcome !== "needs_info";

  return (
    <section className="e" data-dot={call.state} data-call={call.id}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="block w-full text-left"
      >
        <Head
          shop={call.shop}
          tag={call.callback ? "calling back" : undefined}
          chip={call.summary?.chip}
          muted={muted}
          open={open}
        />
        <p
          aria-live="polite"
          className={`${STATUS} ${call.state === "oncall" ? "text-brand" : "text-ink-faint"}`}
        >
          {status}
          {/* The number being phoned. A test number is private: the server sends none */}
          {call.shop.phone && (
            <span className="text-ink-faint">
              {" · "}
              <span className="num">{prettyPhone(call.shop.phone)}</span>
            </span>
          )}
        </p>
        {call.state === "oncall" && call.lines.length > 0 && !open && (
          <div className="tx mt-1.5" aria-live="polite">
            {call.lines.slice(-3).map((l, i, shown) => (
              <TranscriptLine
                key={l.n ?? `i${i}`}
                line={l}
                original={original}
                faded={i < shown.length - 1}
              />
            ))}
          </div>
        )}
        {call.state === "ended" && (
          <p
            className={`mt-0.5 truncate text-[13.5px] ${muted ? "text-ink-faint" : "text-ink-soft"}`}
          >
            {call.summary?.headline ??
              call.reason ??
              (call.lines.length ? "Reading the call…" : "")}
          </p>
        )}
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden"
          >
            <More
              shop={call.shop}
              summary={call.summary}
              lines={call.lines}
              original={original}
              recordingUrl={call.recordingUrl}
            />
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}

function CachedEntry({ result, original }: { result: CachedResult; original: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="e" data-dot="cached">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="block w-full text-left"
      >
        <Head shop={result.shop} chip={result.summary.chip} open={open} />
        <p className={`${STATUS} text-ink-faint`}>
          verified {ago(result.verified_at)} · no call needed
        </p>
        <p className="mt-0.5 truncate text-[13.5px] text-ink-soft">{result.summary.headline}</p>
      </button>
      {open && (
        <More
          shop={result.shop}
          summary={result.summary}
          lines={[]}
          original={original}
          recordingUrl={result.recording_url ?? null}
        />
      )}
    </section>
  );
}

function AnswerEntry({
  answer,
  calls,
  languages,
  summaries,
}: {
  answer: Answer;
  calls: number;
  languages: number;
  summaries: Map<string, CallSummary>;
}) {
  const items = answer.items ?? [];
  const meta = [
    "boliboli",
    calls ? `${calls} call${calls === 1 ? "" : "s"}` : "no calls",
    languages > 1 ? `${languages} languages` : "",
  ].filter(Boolean);
  return (
    <section className="e" data-dot="answer">
      <p className={META}>{meta.join(" · ")}</p>
      <p className="mt-0.5 text-[17px] leading-snug font-medium tracking-[-0.01em] text-pretty">
        {answer.lead}
      </p>
      {answer.recommendation && (
        <p className="mt-2.5 rounded-r-lg border-l-2 border-brand bg-tint px-3 py-2 text-sm leading-snug text-ink-soft">
          Go with <b className="font-semibold text-ink">{answer.recommendation.shop_name}</b>:{" "}
          {answer.recommendation.reason}
        </p>
      )}
      {items.length > 0 && (
        <ul className="mt-3 border-t border-line">
          {items.map((item) => {
            const muted = item.outcome !== "answered";
            const lines = item.lines ?? [];
            return (
              <li key={item.ref} className="border-b border-line py-2.5">
                <div className="flex items-baseline justify-between gap-3">
                  <strong
                    className={`min-w-0 truncate text-[14.5px] font-medium ${muted ? "text-ink-faint" : ""}`}
                  >
                    {item.shop_name}
                  </strong>
                  <span className="flex shrink-0 items-center gap-2">
                    {item.chip && <ChipTag chip={item.chip} muted={muted} />}
                    {item.phone && (
                      <a
                        href={telLink(item.phone)}
                        aria-label={`Call ${item.shop_name}`}
                        className="grid size-7 place-items-center rounded-full text-brand hover:bg-tint"
                      >
                        <Phone size={14} />
                      </a>
                    )}
                  </span>
                </div>
                {(muted || item.phone) && (
                  <p className="font-mono text-[11.5px] leading-5 text-ink-faint">
                    {[
                      muted && outcomeLabel(item.outcome, summaries.get(item.ref)),
                      item.phone && (
                        <span key="num" className="num">
                          {prettyPhone(item.phone)}
                        </span>
                      ),
                    ]
                      .filter(Boolean)
                      .flatMap((part, i) => (i ? [" · ", part] : [part]))}
                  </p>
                )}
                <p
                  className={`text-[13.5px] leading-snug ${muted ? "text-ink-faint" : "text-ink-soft"}`}
                >
                  {item.headline}
                </p>
                {lines.length > 0 && (
                  <p className="mt-0.5 text-[12.5px] leading-snug text-ink-faint">
                    {lines.join(" · ")}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {answer.note && <p className="mt-3 text-sm leading-snug text-ink-soft">{answer.note}</p>}
    </section>
  );
}

/** The thread: every entry on one spine, in the order it happened. */
export function Entries({ entries, original }: { entries: Entry[]; original: boolean }) {
  const summaries = new Map<string, CallSummary>();
  for (const e of entries) {
    if (e.kind === "call" && e.summary) summaries.set(e.id, e.summary);
    if (e.kind === "cached") summaries.set(e.result.id, e.result.summary);
  }
  return (
    <div className="spine">
      {entries.map((e) => {
        switch (e.kind) {
          case "you":
            return <YouEntry key={e.key} text={e.text} emphasis={e.emphasis} />;
          case "master":
            return <MasterEntry key={e.key} said={e.said} />;
          case "call":
            return <CallEntry key={e.key} call={e} original={original} />;
          case "cached":
            return <CachedEntry key={e.key} result={e.result} original={original} />;
          case "answer":
            return (
              <AnswerEntry
                key={e.key}
                answer={e.answer}
                calls={e.calls}
                languages={e.languages}
                summaries={summaries}
              />
            );
        }
      })}
    </div>
  );
}
