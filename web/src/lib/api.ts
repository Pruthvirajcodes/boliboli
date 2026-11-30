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

async function json<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new ApiError(path, res.status, await detailOf(res));
  return res.json() as Promise<T>;
}

export const api = {
  health: () => json<Health>("/api/health"),
  /** Starts a conversation with its first message. */
  createThread: (text: string) => json<{ thread_id: string }>("/api/threads", { text }),
  /** Says something more in a conversation: an answer, a follow-up, "try other shops". */
  postMessage: (threadId: string, text: string) =>
    json<{ ok: boolean }>(`/api/threads/${threadId}/messages`, { text }),
  /** Stops the turn in progress: its calls are hung up and nothing more is dialled. */
  stopTurn: (threadId: string) => json<{ ok: boolean }>(`/api/threads/${threadId}/stop`, {}),
  /** A recorded request, as WAV, to text in whatever language was spoken. */
  transcribe: async (wav: Blob) => {
    const res = await fetch("/api/transcribe", {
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
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/threads/${threadId}`);
  ws.onmessage = (msg) => onEvent(JSON.parse(msg.data as string) as ThreadEvent);
  ws.onclose = (e) => (e.code === 4404 ? onNotFound() : onDropped());
  return () => {
    ws.onclose = null;
    ws.close();
  };
}
