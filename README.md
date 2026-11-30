<h1 align="center">Prices from shops that only answer the phone.</h1>

<p align="center">
  Say what you need. AI phone agents call local shops in their language<br />
  and bring back clear answers you can hear.<br />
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

1. **Speak one request** in any Indian language, or type it: *"a single room PG in HSR under 14k"*, *"dolo 650"*, *"someone to clean my 2BHK tomorrow"*. With a Sarvam key, Sarvam Saaras transcribes it; without one, the browser's speech recognition does.
2. **The master agent reads it.** If a shop will certainly ask something you haven't said (single or sharing, strength and quantity, home size and date), it asks you one to three short questions in the thread. Answer by voice or text, or say *"just call"*.
3. **It writes the call brief** from a playbook of 100 scenarios: the goal, what it knows about you, the questions shops usually ask with their answers, whether your budget matters, and what counts as a complete answer.
4. **It reuses earlier answers.** Results up to 7 days old for the same thing in the same place are shown as *"Verified 2 days ago"* instead of phoning the shop again. Say *"call again"* for fresh calls.
5. **It phones shops in rounds of 3.** Each call opens in the city's language (Kannada in Bengaluru, Tamil in Chennai, Hindi by default), says the call is recorded, and follows the shopkeeper if they switch language. Every line shows live in the thread with its English.
6. **The call agent is a polite connector, not a haggler.** It gets the shop's price and states it. It never names a price of its own and never plays one shop against another. Only if you ask it to bargain does it make one soft ask (*"is any discount possible?"*) and then stop. If the shop asks something it doesn't know, it says it will check with you and call back, and the master asks you in the thread.
7. **Each call ends with a clear outcome and an AI summary** written from the whole transcript: answered, call back after 5 pm, owner not in, not available, needs an answer from you, wrong number, busy, no answer. The whole call is recorded and playable from its entry.
8. **Between rounds the master decides:** finish, try more shops, or call a shop back with your answer. It stops at 4 rounds or about 12 calls per message.
9. **It writes the final answer:** one lead sentence, a recommendation with its reason when there is one, and for each shop a headline and a few plain lines. Keep talking in the same thread: *"not happy, try other shops"*.

## Architecture

```mermaid
flowchart TD
    App["Mobile web app (React PWA): one thread per conversation"]
    Master["Master agent (sarvam-105b + a 100-scenario playbook; rules in SIM mode)"]
    Maps["Shop discovery: Google Maps via Apify, cached for a day"]
    Store["SQLite: results reusable for 7 days, places cache; call recordings on a Docker volume"]

    subgraph Round["A round: 3 calls at once, up to 4 rounds"]
        W1["Call agent 1"]
        W2["Call agent 2"]
        W3["Call agent 3"]
    end

    Sarvam["Sarvam AI (Saaras v3 STT, Bulbul v3 TTS, sarvam-105b)"]
    Tel["Plivo audio streams (bidirectional WebSocket)"]
    Shops["Local shops, in the city's language"]

    App -- "Spoken or typed message" --> Master
    Master -- "Questions, progress, final answer over WebSocket" --> App
    Master -- "What to call, where" --> Maps
    Master -- "Earlier answers, new results" --> Store
    Master -- "Brief per call" --> Round
    Round -- "Outcome and AI summary per call" --> Master
    Round -- "Speech and replies" --> Sarvam
    Round -- "Bidirectional audio" --> Tel
    Tel -- "Outbound phone calls" --> Shops
```

## Features

- **One thread per conversation:** your request, the master agent's questions and honest progress notes, slim live call entries that collapse into a summary, and the final answer. The mic at the bottom continues the same thread; **New chat** starts another.
- **A master agent per request:** asks what is missing, writes the brief, runs calls in rounds, reads every summary and decides what to do next, guided by a playbook of 100 scenarios (medicine, rent, lab tests, repairs, home services, food, education, events, pets, urgent needs and more).
- **No haggling by default:** the agent reports the shop's own price. Bargaining happens only when you ask for it, as one soft question with no number.
- **Budget only where it matters:** said for rent, never for a strip of tablets.
- **Clear call outcomes:** *"Call back after 5 pm"*, *"Owner not in"*, *"Out of stock"*, *"Asked a question"*, each with an AI-written headline, plain detail lines and one chip (price, slot, stock, yes/no, ETA).
- **Voice proof:** every answered call is recorded and playable from its entry, next to the full transcript in the original language and English.
- **Reuse instead of re-calling:** answers up to 7 days old come back as *"Verified N days ago"*.
- **Shop discovery on Google Maps** through Apify (`compass/crawler-google-places`), keeping places with a valid Indian phone number.
- **A safety switch:** `DIAL_REAL_SHOPS` is `false` by default. Shops are still found and reported (*"Found 8 pharmacies near Indiranagar on Google Maps. Test mode: calling the test numbers instead."*), but only your consenting `TEST_SHOPS` are phoned.
- **Runs with no keys:** SIM mode plays scripted shops through the same flow. The home screen then shows a small note that calls are simulated, with a link to the real product at [pruthvii.com/wispr-scaler-hackathon](https://pruthvii.com/wispr-scaler-hackathon).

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
| UI | Tailwind v4, Motion, Lucide, Geist | One thread on a spine: slim call entries collapse into their summary |
| Live state | One pure function from the thread's events to the view | Live streaming and reopened chats render the same way |
| API and calls | Python 3.13, FastAPI, uv | Holds every thread, the master agent and its calls in one process |
| Contract | Pydantic → OpenAPI → `openapi-typescript` | The web app's types are generated from the API models, so they cannot drift |
| User speech | Sarvam Saaras v3 (`/api/transcribe`), browser speech recognition without a key | Hears any Indian language; voice still works with no keys |
| Master agent | Sarvam `sarvam-105b-conversations` with a 100-scenario playbook | Asks what a shop will ask, writes each call's brief, decides between rounds and writes the answer; rules stand in without a key |
| Phone calls (live) | Pipecat 1.17 with Plivo bidirectional `<Stream>` WebSockets ([docs](docs/telephony-plivo-vobiz.md)) | One pipeline per call; Indian `+91` caller ID from a KYC'd Plivo number. Vobiz shares the protocol |
| Vendor speech (live) | Sarvam Saaras v3 (8 kHz, language auto-detect, server-side turn detection) and Bulbul v3 | Hears whichever language the shop speaks; the voice switches to match each reply's script |
| Agent replies (live) | Sarvam `sarvam-105b-conversations` | Same key as speech, so a whole call runs on one vendor |
| Store | SQLite (WAL) on a Docker volume | One process writes, so no database server; call results reused for up to 7 days, map lookups cached for a day, and a 24-hour no-repeat rule |
| Serving | Caddy | One port for the app, API, live events and clips |
| Quality | pytest, ruff, [ty](https://github.com/astral-sh/ty), GitHub Actions | 49 tests run the whole SIM demo over HTTP and WebSocket, plus live-mode logic with Sarvam and Pipecat stubbed; CI also boots `docker compose up` |
| Retries | [stamina](https://github.com/hynek/stamina) | Sarvam calls retry on rate limits, 5xx and timeouts; a failure costs one line's price, never the call |

## SIM mode

SIM mode runs the real flow against scripted shops, with no keys and no phone credits. The master agent (rule-based here, driven by the same playbook), its questions, the rounds, the summaries, the reuse of earlier answers and the final answer are all real; only the shops are scripted. Three scripts cover every request: rooms to rent, medicines, and a general one.

Ask for *"a PG in HSR under 14k"*: the master asks what is missing, phones three shops, reports what came back, phones three more, and answers. One shop asks a question the agent can't answer; reply in the thread and it calls that shop back. Tap **SIM mode** in the header to reset the demo.

## Live mode

Live mode places real calls through Plivo and streams the same events, so the app works unchanged. Shops are looked up on Google Maps through Apify; unless `DIAL_REAL_SHOPS=true`, only the consenting `TEST_SHOPS` numbers are phoned. Per call, a Pipecat pipeline runs Plivo audio → Sarvam speech-to-text → Sarvam LLM → Sarvam voice → Plivo. Each line is translated as it is heard; when the call ends, the AI writes its summary from the whole transcript and the full call is saved as a WAV.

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
├─ api/                FastAPI, threads and the master agent, SIM shops (scripted.py), live calls (phone.py), discovery, clips
│  └─ src/boliboli/    models.py is the shared contract
├─ web/                React PWA
│  └─ src/lib/         api.gen.ts (generated), thread.ts (events to view), speech
└─ scripts/            type generation
```

## Roadmap

- [x] Mobile-first PWA with voice input in any Indian language, an AI-written title and call brief, and a 3-second cancel
- [x] SIM mode with scripted vendors, runnable with `docker compose up` and no keys
- [x] Master agent: up-front questions, rounds of calls, callbacks and a final answer, guided by a 100-scenario playbook
- [x] Earlier answers reused for up to 7 days ("Verified 2 days ago"), with a 24-hour skip for numbers just asked
- [x] One thread per conversation: live transcripts that collapse into AI summaries, clear call outcomes, a recording per call
- [x] Live mode: Plivo calls, Pipecat pipeline, Sarvam speech and replies, an AI summary per call, full-call recordings
- [ ] Spoken follow-ups into a live call
- [ ] Recorded demo of live calls to consenting test numbers
- [ ] Live edge cases: deferred callbacks ("call after 15 min"), numbers shared mid-call
- [x] Google Maps lookup for real shop numbers through Apify, behind `DIAL_REAL_SHOPS` (off by default: only consenting test numbers are phoned)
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
