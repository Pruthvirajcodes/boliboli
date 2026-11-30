<h1 align="center">Prices from shops that only answer the phone.</h1>

<p align="center">
  AI phone agents call local shops in their language, negotiate across calls,<br />
  and bring back prices you can hear.<br />
  <sub>A submission to the <a href="https://hackos.scaler.com/wispr/">Scaler × Wispr Flow "India Runs on Voice"</a> hackathon.</sub>
</p>

<p align="center">
  <a href="https://hackos.scaler.com/wispr/">
    <img src="https://img.shields.io/badge/Hackathon-India%20Runs%20on%20Voice%20(Round%202)-2563EB" alt="Scaler x Wispr Flow India Runs on Voice Round 2" />
  </a>
  <img src="https://img.shields.io/badge/Status-SIM%20works%20%C2%B7%20live%20calls%20in%20testing-D97706" alt="Status: SIM mode works, live calls in testing" />
  <a href=".github/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-ruff%20%C2%B7%20ty%20%C2%B7%20pytest%20%C2%B7%20docker-16A34A" alt="CI: ruff, ty, pytest and docker compose" /></a>
  <img src="https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-0284C7" alt="Frontend: React and TypeScript" />
  <img src="https://img.shields.io/badge/Voice%20Workers-Python%20%2B%20Pipecat-3776AB" alt="Voice Workers: Python and Pipecat" />
  <img src="https://img.shields.io/badge/Speech-Sarvam%20(Saaras%20%2B%20Bulbul)-4B5563" alt="Speech: Sarvam Saaras and Bulbul" />
  <img src="https://img.shields.io/badge/Build-Vite%2B%20%2B%20bun-16A34A" alt="Build: Vite+ and bun" />
</p>

<p align="center">
  <img src="assets/banner.png" alt="boliboli: Say it once. We call every shop. One request fans out to calls in Kannada, Hindi and Tamil, and the Tamil shop drops from ₹13,000 to ₹12,500." width="100%" />
</p>

## About

Most local shops in India do not list prices or availability online. For PG rents, electrical parts, medicine stock, or lab slots, you only find out by calling—often in a language you do not speak. Migrants, students, and tourists in Bengaluru and Mumbai lose time on this every week.

Shops only answer the phone, so BoliBoli phones them for you.

> **Status:** SIM mode works end to end with no keys. Live mode is built (Plivo, Pipecat and Sarvam) and passes an end-to-end run against recorded Hindi shopkeeper audio; real answered calls are in testing.

## How it works

1. **Speak one request** in any Indian language, or type it, for example: *"single room PG in Koramangala under 14k with power backup."* With a Sarvam key, Sarvam Saaras transcribes it; without one, the browser's speech recognition does.
2. **See it understood.** Sarvam's model turns the request into a clean title and writes the brief every call agent follows: the main question, the follow-ups that matter for this kind of purchase, and the price to bargain towards. You have 3 seconds to cancel before calls go out.
3. **Check the public index first.** If someone asked recently and the answer is still within its fresh window (7 days for PG rent, 60 minutes for medicine stock or lab slots), you get an instant zero-call answer marked *"Verified X min ago"*.
4. **Call up to 5 shops in parallel.** Each agent opens in the shop's language, states that the call is recorded, follows the brief, and reads prices back before trusting them. If the shopkeeper answers in another language, the agent switches to it mid-call. Every line shows up live on that shop's card, with its English.
5. **Negotiate across calls.** One coordinator tracks all active calls and passes the lowest quote to the other agents on their next turn: *"bhaiya, paas mein 14k mil raha hai, 12.5k karoge?"*
6. **Return verifiable proof.** Every price, stock, or slot answer is saved with a 6-second audio clip of the vendor saying it. Each result appears on a call card and is stored in the public index for the next person.


## Architecture

```mermaid
flowchart TD
    App["Mobile Web App (React PWA, Sarvam or browser speech)"]
    Coord["API and Call Coordinator (Python + Pipecat)"]
    Index["Public index (SQLite file) + clips, on a Docker volume"]

    subgraph Workers["Parallel Pipecat Call Workers (up to 5)"]
        W1["Call Worker 1"]
        W2["Call Worker 2"]
        WN["Call Worker 3-5"]
    end

    Sarvam["Sarvam AI (Saaras v3 STT, Bulbul v3 TTS, sarvam-105b replies under 15 words)"]
    Tel["Plivo audio streams (bidirectional WebSocket)"]
    Shops["Local Shops (Kannada, Hindi, Tamil, Indian English)"]

    App -- "Spoken request" --> Coord
    Coord -- "Check fresh index and store clips" --> Index
    Coord -- "Live call cards over WebSocket" --> App
    Coord -- "Dispatch calls and share lowest quote" --> Workers
    Workers -- "8 kHz telephony STT and vendor TTS" --> Sarvam
    Workers -- "Bidirectional audio" --> Tel
    Tel -- "Outbound phone calls" --> Shops
```

## Features

- **Zero-call public index:** Checks recent answers first using category fresh windows (7 days for PG rent, 60 minutes for medicine stock and lab slots).
- **Parallel multilingual agents:** Dials up to 5 shops at once and speaks any of Sarvam's 11 languages, following the shopkeeper if they switch.
- **A brief per request:** Sarvam's model writes what to ask and how to bargain for each request, so a PG, a medicine or a course each get the right questions.
- **Cross-call price anchoring:** Shares the lowest quote heard on any call with the other active workers to negotiate down.
- **Verifiable call cards:** Each card shows the call's transcript live, in the shop's language with English under it, plus the anchor tag, extra costs and a playable 6-second vendor clip.

## Telephony edge cases

Real phone calls with noisy lines and rapid Indian speech need explicit guardrails. BoliBoli handles:

- **Backchannels are not interruptions:** Sarvam's server-side turn detection decides when the shop has finished, and the shop can't cut the agent off, so a *"haan?"* never clips the recording notice.
- **Number read-back:** Agents repeat prices and numbers aloud for confirmation before saving them (for example, catching *"chaudah hazaar"* vs *"chalis hazaar"*).
- **Busy or switched-off lines:** Failed dials mark the call card right away with no automatic retry. If Plivo's hangup webhook never arrives, a watchdog ends the card after 45 seconds.
- **24-hour deduplication:** Phone numbers already asked the same question within the last 24 hours are skipped.

## Tech stack

| Layer | Tool | Why |
|---|---|---|
| App | React 19, TypeScript 7, Vite 8 via [Vite+](https://viteplus.dev), bun | One mobile-first screen; `vp check` formats, lints and type-checks in one pass |
| Install | `vite-plugin-pwa` | Installs to the home screen and opens instantly; clips are cached after first play |
| UI | Tailwind v4, Motion, Lucide | Call cards animate in, prices visibly drop when an anchor works |
| Live state | [TanStack DB](https://tanstack.com/db) | Every streamed event updates call cards through live queries |
| API and calls | Python 3.13, FastAPI, uv | Holds the coordinator and every call in one process, so anchors reach the next turn |
| Contract | Pydantic → OpenAPI → `openapi-typescript` | The web app's types are generated from the API models, so they cannot drift |
| User speech | Sarvam Saaras v3 (`/api/transcribe`), browser speech recognition without a key | Hears any Indian language; voice still works with no keys |
| Request brief | Sarvam `sarvam-105b-conversations` (`/api/intent`) | Writes the title and each call's brief in under a second; rules stand in without a key |
| Phone calls (live) | Pipecat 1.17 with Plivo bidirectional `<Stream>` WebSockets ([docs](docs/telephony-plivo-vobiz.md)) | One pipeline per call; Indian `+91` caller ID from a KYC'd Plivo number. Vobiz shares the protocol |
| Vendor speech (live) | Sarvam Saaras v3 (8 kHz, language auto-detect, server-side turn detection) and Bulbul v3 | Hears whichever language the shop speaks; the voice switches to match each reply's script |
| Agent replies (live) | Sarvam `sarvam-105b-conversations` | Same key as speech, so a whole call runs on one vendor |
| Index | SQLite (WAL) on a Docker volume | One process writes, so no database server; facts with freshness windows and a 24-hour no-repeat rule |
| Serving | Caddy | One port for the app, API, live events and clips |
| Quality | pytest, ruff, [ty](https://github.com/astral-sh/ty), GitHub Actions | 49 tests run the whole SIM demo over HTTP and WebSocket, plus live-mode logic with Sarvam and Pipecat stubbed; CI also boots `docker compose up` |
| Retries | [stamina](https://github.com/hynek/stamina) | Sarvam calls retry on rate limits, 5xx and timeouts; a failure costs one line's price, never the call |

## SIM mode

SIM mode runs the real flow against scripted shops, with no keys and no phone credits. The coordinator, anchoring, fresh-index lookups, 24-hour skip and clip saving are all real; only the vendors are scripted. Their clips were recorded offline with macOS Kannada, Hindi and Tamil voices (`api/scripts/make_sim_clips.sh`).

One search gives an instant answer from the index, three live calls, and one switched-off shop. Comfort Stay drops from ₹13,500 to ₹12,500 when the agent tells it a nearby PG quoted ₹13,000. Ask again and every answer comes from the index with zero calls. Tap **SIM mode** in the header to reset the demo.

## Live mode

Live mode places real calls through Plivo to a list of consenting test numbers and streams the same events, so the app works unchanged. Per call, a Pipecat pipeline runs Plivo audio → Sarvam speech-to-text → Sarvam LLM → Sarvam voice → Plivo. Alongside it, a listener translates each line, pulls prices and extra costs out of what the shop said, and saves the shop's last 6 seconds of audio as a WAV clip. It then passes the best quote to the other calls, so their agents negotiate on their next turn.

You need a Sarvam key, a Plivo account with an Indian number, and a public URL Plivo can reach:

```bash
cp .env.example .env          # set MODE=live, SARVAM_API_KEY, PLIVO_*, TEST_SHOPS
cloudflared tunnel --url http://localhost:8080   # put the https URL in PUBLIC_URL
docker compose up
```

If you have a `~/.cloudflared/config.yml` with a catch-all ingress rule, it overrides `--url`; pass `--config` with an empty file. Set `ASK_COOLDOWN_HOURS=0` while rehearsing so the same test numbers can be called again. Live and SIM data live in separate files (`boliboli-live.db`, `boliboli-sim.db`).

## Getting started

```bash
git clone https://github.com/Pruthvirajcodes/boliboli.git
cd boliboli
docker compose up
```

Open http://localhost:8080. No `.env` is needed for SIM mode. Copy `.env.example` to `.env` to add live-mode keys.

The index and live call clips live in the `data` volume. SIM mode resets them on every start so the demo is always the same; live mode keeps them. `docker compose down -v` wipes the volume.

### Develop without Docker

```bash
# API on :8000 (run from the repo root so it reads .env)
uv sync --project api && uv run --project api uvicorn boliboli.main:app --reload

# App on :5173 (proxies /api, /ws and /clips to :8000)
cd web && bun install && bun run dev
```

| Task | Command |
|---|---|
| Check the app (format, lint, types) | `cd web && bunx vp check` |
| Check the API (lint, types, tests) | `cd api && uv run ruff check src tests && uv run ty check src tests && uv run pytest` |
| Regenerate types after changing `api/src/boliboli/models.py` | `./scripts/gen-types.sh` |

```text
boliboli/
├─ compose.yaml        web (Caddy + PWA) on :8080, api on the internal network
├─ api/                FastAPI, coordinator, SIM vendors, live calls (live.py), index, clips
│  └─ src/boliboli/    models.py is the shared contract
├─ web/                React PWA
│  └─ src/lib/         api.gen.ts (generated), TanStack DB store, speech
└─ scripts/            type generation
```

## Roadmap

- [x] Mobile-first PWA with voice input in any Indian language, an AI-written title and call brief, and a 3-second cancel
- [x] SIM mode with scripted vendors, runnable with `docker compose up` and no keys
- [x] Coordinator that anchors calls with the best quote heard elsewhere
- [x] Public index with freshness windows, 24-hour skip, and a clip for every saved fact
- [x] Call cards with a live transcript, anchor tag, extra costs and clip
- [x] Live mode: Plivo calls, Pipecat pipeline, Sarvam speech and replies, price extraction, clips, cross-call anchoring
- [ ] Spoken follow-ups into a live call
- [ ] Recorded demo of live calls to consenting test numbers
- [ ] Live edge cases: deferred callbacks ("call after 15 min"), numbers shared mid-call
- [ ] Google Places lookup for real shop numbers (after Round 2; the demo uses a seeded list of consenting test numbers)
- [x] Indian `+91` caller ID from a KYC'd Plivo number

## Responsible calling

- **Recording disclosure:** Every agent opens the call by stating that the call is recorded.
- **Consenting test numbers first:** During development, live calls are placed only to consenting test numbers.
- **Call restraint:** Numbers asked the same question within 24 hours are skipped, and busy or switched-off numbers are not retried.
- **Regulatory compliance:** Any outbound calling to real shops must comply with TRAI rules on automated and commercial calls in India.

## Hackathon submission

- **Event:** [Scaler × Wispr Flow — "India Runs on Voice"](https://hackos.scaler.com/wispr/)
- **Round:** Round 2 (Nov–Dec 2026)
- **Theme:** Everyday access for all
- **Demo video:** Link coming soon

## Team

- [Pruthvirajcodes](https://github.com/Pruthvirajcodes)
- [KRSHH](https://github.com/KRSHH)
