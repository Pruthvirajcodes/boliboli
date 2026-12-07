import { DEMO, demo, isDemoThread } from "./demo";
import type { Health, ThreadEvent } from "./types";

/** A request the server refused, with its HTTP status (409: a turn is still running;
 * 503: the API has no keys, so it can't phone anyone). */
export class ApiError extends Error {
  status: number;
  /** The server's own sentence for the person, when it sent one. */
  detail: string | null;
  constructor(path: string, status: number, detail: string | null = null) {
    super(`${path} failed with ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

/** The API's `{"detail": "..."}` on a refusal, if that is what came back. */
async function detailOf(res: Response) {
  try {
    const body = (await res.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : null;
  } catch {
    return null;
  }
}

/** What to say when the API is turning requests away (429): its own friendly words. */
export function tooBusy(e: unknown) {
  return e instanceof ApiError && e.status === 429
    ? (e.detail ?? "boliboli is busy right now. Try again in a minute.")
    : null;
}

/** The app's sub-path ("" at the site root), put in front of every API, socket and clip URL. */
export const BASE = import.meta.env.BASE_URL.replace(/\/$/, "");

async function json<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(BASE + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new ApiError(path, res.status, await detailOf(res));
  return res.json() as Promise<T>;
}

/** Real calls go out only once the page's ticket is this old (the server checks 5 s). */
const HUMAN_AFTER_MS = 5200;
let ticket: Promise<{ ticket: string; at: number }> | null = null;

/** The page's proof of a few seconds here, fetched once in the background. */
function pageTicket() {
  ticket ??= json<{ ticket: string }>("/api/ticket").then(
    (t) => ({ ticket: t.ticket, at: Date.now() }),
    (e: unknown) => {
      ticket = null;
      throw e;
    },
  );
  return ticket;
}

/** Starts the page's few-second clock as soon as it opens. */
export function warmTicket() {
  if (!DEMO) pageTicket().catch(() => {});
}

export const api = {
  health: () => json<Health>("/api/health"),
  /** Starts a conversation with its first message: test numbers, or real shops. */
  createThread: async (text: string, real = false) => {
    if (DEMO) return demo.createThread(text);
    if (!real) return json<{ thread_id: string }>("/api/threads", { text });
    const t = await pageTicket();
    const wait = t.at + HUMAN_AFTER_MS - Date.now();
    if (wait > 0) await new Promise((r) => setTimeout(r, wait)); // quietly, no prompt
    try {
      return await json<{ thread_id: string }>("/api/threads", {
        text,
        real: true,
        ticket: t.ticket,
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) ticket = null; // e.g. the server restarted
      throw e;
    }
  },
  /** Says something more in a conversation: an answer, a follow-up, "try other shops". */
  postMessage: async (threadId: string, text: string) => {
    if (!isDemoThread(threadId)) {
      return json<{ ok: boolean }>(`/api/threads/${threadId}/messages`, { text });
    }
    if (!demo.postMessage(threadId, text)) throw new ApiError("demo", 409);
    return { ok: true };
  },
  /** Stops the turn in progress: its calls are hung up and nothing more is dialled. */
  stopTurn: async (threadId: string) => {
    if (!isDemoThread(threadId)) return json<{ ok: boolean }>(`/api/threads/${threadId}/stop`, {});
    demo.stop(threadId);
    return { ok: true };
  },
  /** A recorded request, as WAV, to text in whatever language was spoken. */
  transcribe: async (wav: Blob) => {
    const res = await fetch(BASE + "/api/transcribe", {
      method: "POST",
      headers: { "content-type": "audio/wav" },
      body: wav,
    });
    if (!res.ok) throw new ApiError("/api/transcribe", res.status);
    return res.json() as Promise<{ text: string; language: string | null }>;
  },
};

/** What to say when the API answers 503: it has no keys. */
export const KEYS_NOT_SET = "API keys aren't set up here, so boliboli can't call shops.";

/** True for the API's "API keys not set" refusal. Re-opens the keys dialog. */
export function keysMissing(e: unknown) {
  if (!(e instanceof ApiError) || e.status !== 503) return false;
  dispatchEvent(new Event("boliboli:keys"));
  return true;
}

/**
 * Streams a thread: everything so far, then whatever happens next. The socket stays
 * open across turns. Returns a function that closes it.
 */
export function streamThread(
  threadId: string,
  onEvent: (event: ThreadEvent) => void,
  onNotFound: () => void,
  onDropped: () => void,
) {
  if (isDemoThread(threadId)) return demo.stream(threadId, onEvent, onNotFound);
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}${BASE}/ws/threads/${threadId}`);
  ws.onmessage = (msg) => onEvent(JSON.parse(msg.data as string) as ThreadEvent);
  ws.onclose = (e) => (e.code === 4404 ? onNotFound() : onDropped());
  return () => {
    ws.onclose = null;
    ws.close();
  };
}
