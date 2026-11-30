import { outcomeLabel } from "./format";
import type {
  Answer,
  CachedResult,
  CallSummary,
  MasterSaid,
  Outcome,
  Shop,
  ThreadEvent,
} from "./types";

// One pure function from a thread's events to what the screen shows, so a live
// stream and a copy reopened from this device are drawn by the same code.

export type Line = { n: number | null; speaker: "agent" | "vendor"; said: string; said_en: string };

export type CallView = {
  kind: "call";
  key: string;
  id: string;
  turn: number;
  shop: Shop;
  callback: boolean;
  state: "ringing" | "oncall" | "ended";
  /** When the shop picked up, by this device's clock, for the ticking timer. */
  connectedAt: number | null;
  lines: Line[];
  outcome: Outcome | null;
  reason: string | null;
  seconds: number | null;
  recordingUrl: string | null;
  summary: CallSummary | null;
};

export type Entry =
  | { kind: "you"; key: string; turn: number; text: string; emphasis: string[] }
  | { kind: "master"; key: string; said: MasterSaid }
  | CallView
  | { kind: "cached"; key: string; result: CachedResult }
  | { kind: "answer"; key: string; answer: Answer; calls: number; languages: number };

export type ThreadView = {
  entries: Entry[];
  title: string | null;
  /** The latest answer's opening sentence, for the list of past chats. */
  lead: string | null;
  /** A turn is running: the composer shows progress instead of the mic. */
  busy: boolean;
  /** The master asked something and is waiting for the customer. */
  waiting: boolean;
  status: string;
};

const EMPTY: ThreadView = {
  entries: [],
  title: null,
  lead: null,
  busy: false,
  waiting: false,
  status: "",
};

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** What the status pill says while a turn runs, from what has happened so far. */
function narrate(entries: Entry[], turn: number, last: ThreadEvent | undefined): string {
  if (!last || last.type === "user" || last.type === "understood") return "Reading your request…";
  if (last.type === "master" && last.kind === "thinking") return last.text;
  const calls = entries.filter((e): e is CallView => e.kind === "call" && e.turn === turn);
  const open = calls.filter((c) => c.state !== "ended");
  if (!calls.length) return "Finding shops…";
  if (!open.length) {
    return calls.every((c) => c.summary) ? "Writing the answer…" : "Reading what the shops said…";
  }
  const ringing = open.filter((c) => c.state === "ringing").length;
  const onCall = open.length - ringing;
  if (!onCall && open.length === calls.length) return `Calling ${plural(calls.length, "shop")}`;
  const ended = calls.filter((c) => c.state === "ended");
  const unanswered = ended.filter((c) => c.outcome && c.outcome !== "answered");
  const parts = [
    onCall ? `${onCall} on call` : "",
    ringing ? `${ringing} ringing` : "",
    unanswered.length === 1 && unanswered[0].outcome
      ? `1 ${outcomeLabel(unanswered[0].outcome).toLowerCase()}`
      : ended.length
        ? `${ended.length} done`
        : "",
  ];
  return parts.filter(Boolean).join(" · ");
}

/**
 * `times[i]` is when event i reached this device; it starts each call's timer. Without
 * it (a copy reopened later) the clock starts now, and ended calls show their length.
 */
export function viewOf(events: ThreadEvent[], times: number[] = []): ThreadView {
  if (!events.length) return EMPTY;
  const entries: Entry[] = [];
  const calls = new Map<string, CallView>();
  let title: string | null = null;
  let lead: string | null = null;
  let busy = false;
  let waiting = false;
  let turn = 0;

  events.forEach((event, i) => {
    switch (event.type) {
      case "user":
        turn = event.turn;
        busy = true;
        waiting = false;
        entries.push({ kind: "you", key: `you-${i}`, turn, text: event.text, emphasis: [] });
        break;
      case "understood": {
        title ??= event.title || null;
        const you = entries.findLast((e) => e.kind === "you" && e.turn === event.turn);
        if (you?.kind === "you") you.emphasis = event.emphasis ?? [];
        break;
      }
      case "master":
        entries.push({ kind: "master", key: `master-${i}`, said: event });
        break;
      case "round_started":
        break;
      case "call_started": {
        const call: CallView = {
          kind: "call",
          key: `call-${event.call_id}`,
          id: event.call_id,
          turn: event.turn ?? turn,
          shop: event.shop,
          callback: event.callback ?? false,
          state: "ringing",
          connectedAt: null,
          lines: [],
          outcome: null,
          reason: null,
          seconds: null,
          recordingUrl: null,
          summary: null,
        };
        calls.set(call.id, call);
        entries.push(call);
        break;
      }
      case "call_connected": {
        const call = calls.get(event.call_id);
        if (call && call.state === "ringing") {
          call.state = "oncall";
          call.connectedAt = times[i] || Date.now();
        }
        break;
      }
      case "line": {
        const call = calls.get(event.call_id);
        if (!call) break;
        if (call.state === "ringing") {
          call.state = "oncall";
          call.connectedAt = times[i] || Date.now();
        }
        const line: Line = {
          n: event.n ?? null,
          speaker: event.speaker,
          said: event.said,
          said_en: event.said_en,
        };
        // A line comes once as soon as it's heard, then again with its English.
        const at = line.n === null ? -1 : call.lines.findIndex((l) => l.n === line.n);
        if (at >= 0) call.lines[at] = line;
        else call.lines.push(line);
        break;
      }
      case "call_ended": {
        const call = calls.get(event.call_id);
        if (!call) break;
        call.state = "ended";
        call.outcome = event.outcome ?? "answered";
        call.reason = event.reason ?? null;
        call.seconds = event.seconds ?? null;
        call.recordingUrl = event.recording_url ?? null;
        break;
      }
      case "call_summary": {
        const call = calls.get(event.call_id);
        if (!call) break;
        call.summary = event.summary;
        call.outcome = event.summary.outcome; // the AI's reading has the final word
        break;
      }
      case "cached_result":
        entries.push({ kind: "cached", key: `cached-${event.id}-${i}`, result: event });
        break;
      case "answer": {
        const mine = [...calls.values()].filter((c) => c.turn === event.turn);
        lead = event.lead;
        entries.push({
          kind: "answer",
          key: `answer-${i}`,
          answer: event,
          calls: mine.length,
          languages: new Set(mine.map((c) => c.shop.language)).size,
        });
        break;
      }
      case "done":
        busy = false;
        waiting = event.waiting ?? false;
        break;
    }
  });

  const status = busy ? narrate(entries, turn, events.at(-1)) : waiting ? "Answer to continue" : "";
  return { entries, title, lead, busy, waiting, status };
}
