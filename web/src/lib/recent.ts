import type { Intent } from "./types";

// Remembers what each search asked for, so /s/:id can show it after a reload.
const key = (id: string) => `boliboli:search:${id}`;

export function rememberSearch(id: string, intent: Intent) {
  try {
    sessionStorage.setItem(key(id), JSON.stringify(intent));
  } catch {
    // Private mode or storage blocked: the page still works, just without the request text.
  }
}

export function recallSearch(id: string): Intent | null {
  try {
    const raw = sessionStorage.getItem(key(id));
    return raw ? (JSON.parse(raw) as Intent) : null;
  } catch {
    return null;
  }
}
