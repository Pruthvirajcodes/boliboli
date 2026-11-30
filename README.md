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
  <img src="https://img.shields.io/badge/Status-SIM%20mode%20works-D97706" alt="Status: SIM mode works" />
  <img src="https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-0284C7" alt="Frontend: React and TypeScript" />
  <img src="https://img.shields.io/badge/Voice%20Workers-Python%20%2B%20Pipecat-3776AB" alt="Voice Workers: Python and Pipecat" />
  <img src="https://img.shields.io/badge/Speech-Wispr%20Flow%20%2B%20Sarvam-4B5563" alt="Speech: Wispr Flow and Sarvam" />
  <img src="https://img.shields.io/badge/Build-Vite%2B%20%2B%20bun-16A34A" alt="Build: Vite+ and bun" />
</p>

<p align="center">
  <img src="assets/banner.png" alt="boliboli: Say it once. We call every shop. One request fans out to calls in Kannada, Hindi and Tamil, and the Tamil shop drops from ₹13,000 to ₹12,500." width="100%" />
</p>

## About

Most local shops in India do not list prices or availability online. For PG rents, electrical parts, medicine stock, or lab slots, you only find out by calling—often in a language you do not speak. Migrants, students, and tourists in Bengaluru and Mumbai lose time on this every week.

Shops only answer the phone, so BoliBoli is planned to phone them for you.

> **Status:** SIM mode works end to end with no keys. Live phone calls are next.

## How it works

1. **Speak one request** in Hinglish or English, for example: *"single room PG in Koramangala under 14k with power backup."*
2. **Confirm intent chips** (`Koramangala · Single room · ≤₹14,000 · Power backup`). You can edit any chip, and you have 3 seconds to cancel before calls go out.
3. **Check the public index first.** If someone asked recently and the answer is still within its fresh window (7 days for PG rent, 60 minutes for medicine stock or lab slots), you get an instant zero-call answer marked *"Verified X min ago"*.
4. **Call up to 5 shops in parallel.** Each agent speaks the vendor's language (Kannada, Hindi, Tamil, or Indian English), states that the call is recorded, asks one hidden-cost question (such as deposit, electricity, or maintenance), and reads prices and numbers back before trusting them.
5. **Negotiate across calls.** One coordinator tracks all active calls and passes the lowest quote to the other agents on their next turn: *"bhaiya, paas mein 14k mil raha hai, 12.5k karoge?"*
6. **Return verifiable proof.** Every price, stock, or slot answer is saved with a 5-second audio clip of the vendor saying it. Each result appears on a call card and is stored in the public index for the next person.

You can also speak a follow-up into any live call card, and the agent will ask the shop in its language.

## Architecture

```mermaid
flowchart TD
    App["Mobile Web App (React + Wispr Flow)"]
    Coord["API and Call Coordinator (Python + Pipecat)"]
    Places["Google Places API (Shop Numbers)"]
    Supa["Public index (SQLite in SIM, Postgres live) + clips"]

    subgraph Workers["Parallel Pipecat Call Workers (up to 5)"]
        W1["Call Worker 1"]
        W2["Call Worker 2"]
        WN["Call Worker 3-5"]
    end

    Sarvam["Sarvam AI (Saaras v4 STT + Bulbul TTS)"]
    LLM["Fast Swappable LLM (replies under 15 words)"]
    Tel["Plivo / Vobiz Audio Streams (bidirectional WebSocket)"]
    Shops["Local Shops (Kannada, Hindi, Tamil, Indian English)"]

    App -- "Spoken request and live follow-ups" --> Coord
    Coord -- "Check fresh index and store clips" --> Supa
    Coord -- "Live call cards over WebSocket" --> App
    Coord -- "Fetch shop numbers" --> Places
    Coord -- "Dispatch calls and share lowest quote" --> Workers
    Workers -- "8 kHz telephony STT and vendor TTS" --> Sarvam
    Workers -- "Short turn replies" --> LLM
    Workers -- "Bidirectional audio" --> Tel
    Tel -- "Outbound phone calls" --> Shops
```

## Features

- **Zero-call public index:** Checks recent answers first using category fresh windows (7 days for PG rent, 60 minutes for medicine stock and lab slots).
- **Parallel multilingual agents:** Dials up to 5 shops at once in Kannada, Hindi, Tamil, and Indian English.
- **Cross-call price anchoring:** Shares the lowest quote heard on any call with the other active workers to negotiate down.
- **Verifiable call cards:** Each card displays a language badge, English transcript, anchor tag, total cost breakdown, playable 5-second vendor clip, and a WhatsApp share button.
- **Live follow-up questions:** Speak a follow-up directly into an active call card; the worker translates and asks the vendor on the line.

## Telephony edge cases

Real phone calls with noisy lines and rapid Indian speech require explicit guardrails. BoliBoli is designed to handle:

- **Backchannels are not interruptions:** Short listening cues like *"haan"*, *"achha"*, and *"hmm"* do not cut off the agent mid-sentence.
- **Number read-back:** Agents repeat prices and numbers aloud for confirmation before saving them (for example, catching *"chaudah hazaar"* vs *"chalis hazaar"*).
- **Busy or switched-off lines:** Failed dials mark the call card right away with no automatic retry.
- **Deferred callbacks:** When a vendor says *"call after 15 min"*, the system schedules a callback instead of redialing immediately.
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
| User speech | Browser speech recognition now, Wispr Flow API in live mode | Voice works with no keys; Wispr's API is gated |
| Phone calls (live) | Pipecat with Plivo & Vobiz bidirectional `<Stream>` WebSockets ([docs](docs/telephony-plivo-vobiz.md)) | Shared XML + WebSocket protocol; Indian `+91` caller IDs via Vobiz/Plivo |
| Vendor speech (live) | Sarvam Saaras v4 (8 kHz) and Bulbul | Hears and speaks Kannada, Hindi, Tamil and Indian English on phone lines |
| Index | SQLite in SIM mode, Postgres in live mode | Facts with freshness windows and a 24-hour no-repeat rule |
| Serving | Caddy | One port for the app, API, live events and clips |

## SIM mode

SIM mode runs the real flow against scripted shops, with no keys and no phone credits. The coordinator, anchoring, fresh-index lookups, 24-hour skip and clip saving are all real; only the vendors are scripted. Their clips were recorded offline with macOS Kannada, Hindi and Tamil voices (`api/scripts/make_sim_clips.sh`).

One search gives an instant answer from the index, three live calls, and one switched-off shop. Comfort Stay drops from ₹13,500 to ₹12,500 when the agent tells it a nearby PG quoted ₹13,000. Ask again and every answer comes from the index with zero calls. Tap **SIM mode** in the header to reset the demo.

## Getting started

```bash
git clone https://github.com/Pruthvirajcodes/boliboli.git
cd boliboli
docker compose up
```

Open http://localhost:8080. No `.env` is needed for SIM mode. Copy `.env.example` to `.env` to add live-mode keys.

### Develop without Docker

```bash
# API on :8000
cd api && uv sync && uv run uvicorn boliboli.main:app --reload

# App on :5173 (proxies /api, /ws and /clips to :8000)
cd web && bun install && bun run dev
```

| Task | Command |
|---|---|
| Check the app (format, lint, types) | `cd web && bunx vp check` |
| Check the API | `cd api && uv run ruff check src && uv run ruff format src` |
| Regenerate types after changing `api/src/boliboli/models.py` | `./scripts/gen-types.sh` |

```text
boliboli/
├─ compose.yaml        web (Caddy + PWA) on :8080, api on the internal network
├─ api/                FastAPI, coordinator, SIM vendors, index, clips
│  └─ src/boliboli/    models.py is the shared contract
├─ web/                React PWA
│  └─ src/lib/         api.gen.ts (generated), TanStack DB store, speech
└─ scripts/            type generation
```

## Roadmap

- [x] Mobile-first PWA with voice input, editable intent chips and a 3-second cancel
- [x] SIM mode with scripted vendors, runnable with `docker compose up` and no keys
- [x] Coordinator that anchors calls with the best quote heard elsewhere
- [x] Public index with freshness windows, 24-hour skip, and a clip for every saved fact
- [x] Call cards with language badge, transcript, anchor tag, cost breakdown, clip and WhatsApp share
- [ ] Wispr Flow for the user's speech, and spoken follow-ups into a live call
- [ ] Live calls to consenting test numbers with Pipecat, Plivo / Vobiz `<Stream>`, Sarvam Saaras v4 and Bulbul
- [ ] Live edge cases: backchannels, number read-back from speech, callbacks, numbers shared mid-call
- [ ] Google Places lookup for real shop numbers
- [ ] Indian caller IDs via Exotel, Plivo or Vobiz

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
