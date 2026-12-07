// Passes pruthvii.com/wispr-scaler-hackathon/* (pages, API and WebSockets) to the
// BoliBoli server unchanged, through a Cloudflare Tunnel (Workers VPC). The app is
// built for that sub-path (BASE_PATH), so nothing is rewritten.
//
// Two extras for analytics (PostHog, US cloud):
// - /ingest/* goes to PostHog, so the page's events and session replays aren't
//   dropped by ad blockers as a third-party request would be.
// - Every time the app opens it fetches /api/ticket (even when its offline cache serves
//   the page), and each of those is logged here as a "site_visit" event, so a visit
//   shows up even when PostHog's script is blocked.
const PREFIX = "/wispr-scaler-hackathon";
const INGEST = `${PREFIX}/ingest`;
const POSTHOG = "https://us.i.posthog.com";
const POSTHOG_ASSETS = "https://us-assets.i.posthog.com";

interface Env {
  BOLIBOLI: Fetcher;
  POSTHOG_KEY: string;
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname === PREFIX) {
      url.pathname = `${PREFIX}/`;
      return Response.redirect(url.toString(), 308);
    }
    const visitor = request.headers.get("cf-connecting-ip") ?? "";
    if (url.pathname.startsWith(`${INGEST}/`)) return ingest(request, url, visitor);

    if (env.POSTHOG_KEY && request.method === "GET" && url.pathname === `${PREFIX}/api/ticket`) {
      ctx.waitUntil(logVisit(request, url, visitor, env.POSTHOG_KEY).catch(() => {}));
    }
    const target = new URL(url.pathname + url.search, "http://web:3000");
    const forwarded = new Request(target, request);
    forwarded.headers.set("x-forwarded-for", visitor);
    forwarded.headers.set("x-forwarded-proto", "https");
    forwarded.headers.set("x-forwarded-host", url.host);
    return env.BOLIBOLI.fetch(forwarded, { redirect: "manual" });
  },
};

/** PostHog's own events, scripts and replays, passed through. */
async function ingest(request: Request, url: URL, visitor: string): Promise<Response> {
  const path = url.pathname.slice(INGEST.length);
  const host = path.startsWith("/static/") ? POSTHOG_ASSETS : POSTHOG;
  const forwarded = new Request(host + path + url.search, request);
  forwarded.headers.delete("cookie");
  forwarded.headers.set("x-forwarded-for", visitor); // the visitor's location, not ours
  const response = await fetch(forwarded);
  if (!path.startsWith("/flags") && !path.startsWith("/array/")) return response;
  // PostHog's config points events at /i/v0/e/, a path common blocklists block on any
  // domain. Its older /e/ endpoint takes the same events and isn't on those lists.
  const body = (await response.text()).replaceAll("/i/v0/e/", "/e/");
  const headers = new Headers(response.headers);
  headers.delete("content-length");
  headers.delete("content-encoding");
  return new Response(body, { status: response.status, headers });
}

/** The visitor's PostHog id from its cookie, so this joins their replay; else a stand-in. */
async function visitorId(request: Request, key: string, visitor: string) {
  const cookies = request.headers.get("cookie") ?? "";
  const name = `ph_${key}_posthog=`;
  const raw = cookies.split(/;\s*/).find((c) => c.startsWith(name));
  if (raw) {
    try {
      const id = JSON.parse(decodeURIComponent(raw.slice(name.length))).distinct_id;
      if (typeof id === "string" && id) return id;
    } catch {
      // not ours to read: fall through
    }
  }
  const agent = request.headers.get("user-agent") ?? "";
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(visitor + agent));
  const hex = [...new Uint8Array(digest).slice(0, 8)].map((b) => b.toString(16).padStart(2, "0"));
  return `visitor-${hex.join("")}`;
}

async function logVisit(request: Request, url: URL, visitor: string, key: string) {
  const cf = (request.cf ?? {}) as Record<string, unknown>;
  const page = request.headers.get("referer") ?? url.toString(); // the page that opened
  await fetch(`${POSTHOG}/i/v0/e/`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      api_key: key,
      event: "site_visit",
      distinct_id: await visitorId(request, key, visitor),
      properties: {
        $current_url: page,
        $pathname: new URL(page).pathname,
        $ip: visitor,
        $raw_user_agent: request.headers.get("user-agent") ?? "",
        country: cf.country,
        city: cf.city,
        region: cf.region,
        asn_org: cf.asOrganization, // e.g. a company or college network
        source: "server",
      },
    }),
  });
}
