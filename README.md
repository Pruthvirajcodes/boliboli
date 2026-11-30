<p align="center">
  <img src="assets/icon.png" alt="BoliBoli logo" width="88" />
</p>

<h1 align="center">BoliBoli</h1>

<p align="center">Say what you need out loud, and skip calling ten local shops yourself.</p>

<p align="center">
  <a href="https://hackos.scaler.com/wispr/">
    <img src="https://img.shields.io/badge/Hackathon-India%20Runs%20on%20Voice%20(Round%202)-2563EB" alt="Scaler x Wispr Flow India Runs on Voice Round 2" />
  </a>
  <img src="https://img.shields.io/badge/Status-working%20%C2%B7%20tested%20on%20real%20calls-16A34A" alt="Status: working, tested on real calls" />
  <a href=".github/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-ruff%20%C2%B7%20ty%20%C2%B7%20pytest%20%C2%B7%20docker-16A34A" alt="CI: ruff, ty, pytest and docker compose" /></a>
  <img src="https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-0284C7" alt="Frontend: React and TypeScript" />
  <img src="https://img.shields.io/badge/Voice%20Workers-Python%20%2B%20Pipecat-3776AB" alt="Voice Workers: Python and Pipecat" />
  <img src="https://img.shields.io/badge/Speech-Sarvam%20(Saaras%20%2B%20Bulbul)-4B5563" alt="Speech: Sarvam Saaras and Bulbul" />
  <img src="https://img.shields.io/badge/Build-Vite%2B%20%2B%20bun-16A34A" alt="Build: Vite+ and bun" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-4B5563" alt="License: MIT" /></a>
</p>

## How it works

![How BoliBoli works](docs/how-it-works.png)

You speak once; BoliBoli phones the shops in their language and tells you who has it, and at what price.

## Features

- Ask by voice or text in any Indian language, and keep talking in the same thread.
- A master agent asks one to three quick questions, phones shops in rounds, and writes one clear answer.
- Calls open in the city's language and follow the shopkeeper if they switch, across 11 languages.
- It reports the shop's own price and never haggles unless you ask it to.
- Every call has a live transcript, a summary, a clear outcome ("call back after 5 pm") and a recording.
- Shops come from Google Maps, and answers are reused for up to 7 days.

## Tech stack

| Layer | Tech |
|---|---|
| App | React 19, TypeScript, Vite+, Tailwind v4, bun |
| API | Python 3.13, FastAPI, uv, SQLite |
| Phone calls | Pipecat, Plivo |
| Speech and reasoning | Sarvam (Saaras, Bulbul, sarvam-105b) |
| Finding shops | Google Maps through Apify |
| Checks | ruff, ty, pytest, GitHub Actions, Docker Compose |

## Getting started

```bash
docker compose up
```

Open http://localhost:3000. It starts with no keys, and the home screen points to the live product. To add keys, run `cp .env.example .env` and fill it in.

Shops found on Google Maps are dialed only when `DIAL_REAL_SHOPS=true`; otherwise calls go to the `TEST_SHOPS` numbers.

## License

[MIT](LICENSE)
