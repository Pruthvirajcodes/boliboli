import type { PostHog } from "posthog-js/dist/module.full.no-external";
import { BASE } from "./api";

/**
 * Product analytics and session replay (PostHog), only in builds given a project key
 * (VITE_POSTHOG_KEY). Events go through this site's own /ingest path, which the
 * pruthvii.com Worker passes to PostHog, so ad blockers don't drop them.
 */
let client: PostHog | null = null;
const queued: [string, Record<string, unknown> | undefined][] = [];

export async function startAnalytics() {
  const key = import.meta.env.VITE_POSTHOG_KEY as string | undefined;
  if (!key) return;
  // Loaded after the app, so the first screen never waits on it. The "full, no-external"
  // build has the session recorder inside it: blocklists stop PostHog fetching it later.
  const { default: posthog } = await import("posthog-js/dist/module.full.no-external");
  posthog.init(key, {
    api_host: `${location.origin}${BASE}/ingest`,
    ui_host: "https://us.posthog.com",
    defaults: "2026-08-30",
    person_profiles: "always", // every visitor gets a profile, signed in or not
    capture_pageview: "history_change", // the app changes pages without reloading
    session_recording: {
      maskAllInputs: false, // requests are what we want to see; nothing typed is secret
      blockSelector: ".num", // phone numbers stay out of recordings
    },
  });
  client = posthog;
  for (const [event, properties] of queued.splice(0)) posthog.capture(event, properties);
}

/** Something a visitor did that matters, e.g. switching on real calls. */
export function track(event: string, properties?: Record<string, unknown>) {
  if (!import.meta.env.VITE_POSTHOG_KEY) return;
  if (client) client.capture(event, properties);
  else queued.push([event, properties]);
}
