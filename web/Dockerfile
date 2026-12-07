FROM oven/bun:1.3.11 AS build
WORKDIR /app
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile
COPY . .
# e.g. /wispr-scaler-hackathon/ to serve under a sub-path
ARG BASE_PATH=/
# PostHog project key (public by design); empty: no analytics
ARG VITE_POSTHOG_KEY=
RUN BASE_PATH=$BASE_PATH VITE_POSTHOG_KEY=$VITE_POSTHOG_KEY bun run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 3000
