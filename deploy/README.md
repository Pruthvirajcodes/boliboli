# Deploying BoliBoli

Live at https://pruthvii.com/wispr-scaler-hackathon/, served from a netcup root server.

- `netcup/`: server-only files. On the server, the repo lives in `/opt/boliboli`, with
  `compose.override.yml` next to `docker-compose.yml` and `Caddyfile.edge` at `edge/Caddyfile`.
  The edge Caddy holds the HTTPS certificate for the netcup hostname. Plivo reaches the API there
  directly (`PUBLIC_URL`). The server's `.env` sets `BASE_PATH=/wispr-scaler-hackathon/`,
  `PUBLIC_URL=https://pruthvii.com/wispr-scaler-hackathon` `ALLOW_REAL_CALLS=true` and `POSTHOG_KEY`.
- `pruthvii-route/`: a Cloudflare Worker on the `pruthvii.com/wispr-scaler-hackathon*` routes
  that proxies to the server. It also passes `/ingest/*` to PostHog (US cloud) and logs a
  `site_visit` event each time the app opens. Deploy with `bunx wrangler deploy` from that folder.

Update the server: `rsync` the repo to `/opt/boliboli` (skip `.env`, `data`, `node_modules`),
then `ssh netcup 'cd /opt/boliboli && docker compose up -d --build'`.
