import type { Health, Intent, LiveEvent } from "./types";

async function json<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${path} failed with ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  health: () => json<Health>("/api/health"),
  intent: (text: string) => json<Intent>("/api/intent", { text }),
  search: (intent: Intent) => json<{ search_id: string }>("/api/searches", { intent }),
  resetSim: () => json<Health>("/api/sim/reset", {}),
  /** A recorded request, as WAV, to text in whatever language was spoken. */
  transcribe: async (wav: Blob) => {
    const res = await fetch("/api/transcribe", {
      method: "POST",
      headers: { "content-type": "audio/wav" },
      body: wav,
    });
    if (!res.ok) throw new Error(`/api/transcribe failed with ${res.status}`);
    return res.json() as Promise<{ text: string; language: string | null }>;
  },
};

/** Streams a search's live events. Returns a function that closes the socket. */
export function streamSearch(
  searchId: string,
  onEvent: (event: LiveEvent) => void,
  onNotFound?: () => void,
  onDropped?: () => void,
) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/searches/${searchId}`);
  let finished = false;
  ws.onmessage = (msg) => {
    const event = JSON.parse(msg.data as string) as LiveEvent;
    if (event.type === "done") finished = true;
    onEvent(event);
  };
  ws.onclose = (e) => {
    if (e.code === 4404) onNotFound?.();
    else if (!finished) onDropped?.(); // the server went away mid-search
  };
  return () => {
    ws.onclose = null;
    ws.close();
  };
}
