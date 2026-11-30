import type { Health, ThreadEvent } from "./types";

/** A request the server refused, with its HTTP status (409: a turn is still running). */
export class ApiError extends Error {
  status: number;
  constructor(path: string, status: number) {
    super(`${path} failed with ${status}`);
    this.status = status;
  }
}

async function json<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new ApiError(path, res.status);
  return res.json() as Promise<T>;
}

export const api = {
  health: () => json<Health>("/api/health"),
  /** Starts a conversation with its first message. */
  createThread: (text: string) => json<{ thread_id: string }>("/api/threads", { text }),
  /** Says something more in a conversation: an answer, a follow-up, "try other shops". */
  postMessage: (threadId: string, text: string) =>
    json<{ ok: boolean }>(`/api/threads/${threadId}/messages`, { text }),
  resetSim: () => json<Health>("/api/sim/reset", {}),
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
