<p align="center">
  <img src="assets/icon.png" alt="BoliBoli icon" width="120" />
</p>

<p align="center">
  <img src="assets/banner.png" alt="boliboli: Say it once. We call every shop. One request fans out to calls in Kannada, Hindi and Tamil, and the Tamil shop drops from ₹13,000 to ₹12,500." width="100%" />
</p>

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
  <img src="https://img.shields.io/badge/Status-Early%20Development-D97706" alt="Status: Early Development" />
  <img src="https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-0284C7" alt="Frontend: React and TypeScript" />
  <img src="https://img.shields.io/badge/Voice%20Workers-Python%20%2B%20Pipecat-3776AB" alt="Voice Workers: Python and Pipecat" />
  <img src="https://img.shields.io/badge/Speech-Wispr%20Flow%20%2B%20Sarvam-4B5563" alt="Speech: Wispr Flow and Sarvam" />
  <img src="https://img.shields.io/badge/Data-Supabase-16A34A" alt="Data: Supabase" />
</p>

## About

Most local shops in India do not list prices or availability online. For PG rents, electrical parts, medicine stock, or lab slots, you only find out by calling—often in a language you do not speak. Migrants, students, and tourists in Bengaluru and Mumbai lose time on this every week.

Shops only answer the phone, so BoliBoli is planned to phone them for you.

> **Status:** Early development (foundations only). This repository currently holds the product design and planned architecture; application code is not implemented yet.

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
    Supa["Supabase (Postgres, Storage, Realtime)"]

    subgraph Workers["Parallel Pipecat Call Workers (up to 5)"]
        W1["Call Worker 1"]
        W2["Call Worker 2"]
        WN["Call Worker 3-5"]
    end

    Sarvam["Sarvam AI (Saaras v4 STT + Bulbul TTS)"]
    LLM["Fast Swappable LLM (replies under 15 words)"]
    Tel["Twilio Media Streams (Exotel / Plivo / Vobiz later)"]
    Shops["Local Shops (Kannada, Hindi, Tamil, Indian English)"]

    App -- "Spoken request and live follow-ups" --> Coord
    Coord -- "Check fresh index and store clips" --> Supa
    Supa -- "Live call cards and audio clips" --> App
    Coord -- "Fetch shop numbers" --> Places
    Coord -- "Dispatch calls and share lowest quote" --> Workers
    Workers -- "8 kHz telephony STT and vendor TTS" --> Sarvam
    Workers -- "Short turn replies" --> LLM
    Workers -- "Bidirectional audio" --> Tel
    Tel -- "Outbound phone calls" --> Shops
```

## Planned features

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

## Planned tech stack

| Layer | Tool | Why |
|---|---|---|
| Frontend | React + Tailwind (Vite, TypeScript, bun) | Single mobile-first screen for voice input, intent chips, and live call cards |
| User speech | Wispr Flow API (Sarvam fallback) | Transcribes Hinglish/English requests behind a `transcribe()` interface while Wispr API access is gated |
| Call worker & coordinator | Python + Pipecat (uv) | Runs parallel call workers and the cross-call coordinator in one process |
| Telephony | Twilio Media Streams; Exotel, Plivo, or Vobiz later | Twilio handles demo media streams; Indian providers are the path to Indian caller IDs |
| Vendor speech-to-text | Sarvam Saaras v4 | Real-time 8 kHz telephony speech recognition for Indian languages |
| Agent voice (TTS) | Sarvam Bulbul | Speaks to vendors in Kannada, Hindi, Tamil, and Indian English |
| LLM | Fast swappable LLM | Kept provider-agnostic with replies constrained under 15 words for phone latency |
| Shop lookup | Google Places API (New) | Supplies local shop phone numbers for a query and location |
| Data & realtime | Supabase | Postgres for structured facts, Storage for 5-second clips, and Realtime for live call cards |

## SIM mode

The first implementation milestone is **SIM mode**: a local simulation powered by scripted vendor replies. It is planned to run the entire UI, coordinator, cross-call price anchoring, and call cards through `docker compose up` without API keys or phone credits. Live telephony calls come after SIM mode works end to end.

## Getting started (coming soon)

> No runnable application code is committed yet. The setup below describes the planned local workflow.

```bash
git clone https://github.com/Pruthvirajcodes/boliboli.git
cd boliboli
cp .env.example .env
docker compose up
```

SIM mode will run without credentials. Live calling will use the following planned environment variables in `.env`:

| Variable | Purpose |
|---|---|
| `WISPR_API_KEY` | User speech transcription via Wispr Flow API |
| `SARVAM_API_KEY` | Vendor STT (Saaras v4), agent TTS (Bulbul), and fallback user STT |
| `TWILIO_ACCOUNT_SID` | Twilio account identifier for Media Streams demo calls |
| `TWILIO_AUTH_TOKEN` | Twilio authentication token |
| `GOOGLE_PLACES_API_KEY` | Shop discovery and phone number lookup |
| `SUPABASE_URL` | Supabase project URL (Postgres, Storage, Realtime) |
| `SUPABASE_ANON_KEY` | Supabase public client key |
| `LLM_API_KEY` | API key for the configured fast LLM provider |

## Roadmap

- [ ] Mobile-first React app with voice input, editable intent chips, and 3-second cancel timer
- [ ] SIM mode with scripted vendor replies running via `docker compose up` (no keys or phone credits)
- [ ] Supabase schema for the public index, fresh windows, and 5-second audio clip storage
- [ ] Python + Pipecat parallel call workers and cross-call price coordinator
- [ ] Live call cards with language badge, English transcript, anchor tag, total cost breakdown, clip playback, live follow-up, and WhatsApp share
- [ ] Live outbound calls to consenting test numbers using Twilio Media Streams, Sarvam Saaras v4, and Sarvam Bulbul
- [ ] Telephony edge-case handling (backchannels, number read-back, callbacks, 24-hour cooldown)
- [ ] End-to-end demo milestone: one spoken request returns one zero-call answer and three live calls, an anchor lowers a quote, and every saved fact includes a playable clip
- [ ] Indian caller ID support via Exotel, Plivo, or Vobiz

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
