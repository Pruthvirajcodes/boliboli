# Telephony Reference: Plivo & Vobiz

BoliBoli uses **Plivo** and **Vobiz** for live outbound Indian (`+91`) phone calls with bidirectional WebSocket audio streaming (`<Stream>`).

> **Why we dropped Twilio:** As of late 2026, Twilio's free trial is capped at 75 voice minutes, 5 verified numbers, and **explicitly blocks `<Stream>`, `<Record>`, and `<ConversationRelay>`** on trial accounts. Both Plivo and Vobiz support full bidirectional `<Stream>` WebSockets out of the box and share a nearly identical XML + WebSocket protocol, so one adapter supports both via `TELEPHONY_PROVIDER=plivo|vobiz`.

---

## 1. Provider Comparison (India `+91`)

| Capability | Plivo | Vobiz |
|---|---|---|
| **Base API URL** | `https://api.plivo.com/v1/Account/{auth_id}/Call/` | `https://api.vobiz.ai/api/v1/Account/{auth_id}/Call/` |
| **Auth** | HTTP Basic Auth (`auth_id:auth_token`) | Headers `X-Auth-ID` & `X-Auth-Token` |
| **Free trial** | $10 credits (~800–2,000 India mins), 3 weeks, 50 concurrent calls | ₹25 credits (~60 mins), $0 forever sandbox, 3 concurrent calls |
| **Post-trial India rate** | ₹0.38/min (India data region, Audio Streaming included) | ₹0.42–₹0.45/min SIP · ₹0.65/min WebSocket (noise cancellation included) |
| **India `+91` KYC** | India business KYC (GST / COI / Udyam) for domestic India region | Individual PAN / Aadhaar KYC supported; `+91` DID from ₹500/mo |
| **Outbound codecs (`playAudio`)** | `audio/x-mulaw` (8 kHz), `audio/x-l16` (8 / 16 kHz) | `audio/x-mulaw` (8 kHz), `audio/x-l16` (8 / 16 / 24 kHz) |
| **Inbound `stop` event** | Emitted on call end | **Not emitted** — detect call end via WebSocket close |

---

## 2. Placing an Outbound Call

### Plivo (`POST /v1/Account/{auth_id}/Call/`)
```bash
curl -X POST "https://api.plivo.com/v1/Account/${PLIVO_AUTH_ID}/Call/" \
  -u "${PLIVO_AUTH_ID}:${PLIVO_AUTH_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "from": "+91XXXXXXXXXX",
    "to": "+91YYYYYYYYYY",
    "answer_url": "https://your-public-url/api/telephony/answer?call_id=...",
    "answer_method": "POST",
    "hangup_url": "https://your-public-url/api/telephony/hangup?call_id=...",
    "machine_detection": "true"
  }'
```

### Vobiz (`POST /api/v1/Account/{auth_id}/Call/`)
```bash
curl -X POST "https://api.vobiz.ai/api/v1/Account/${VOBIZ_AUTH_ID}/Call/" \
  -H "X-Auth-ID: ${VOBIZ_AUTH_ID}" \
  -H "X-Auth-Token: ${VOBIZ_AUTH_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "from": "+91XXXXXXXXXX",
    "to": "+91YYYYYYYYYY",
    "answer_url": "https://your-public-url/api/telephony/answer?call_id=...",
    "answer_method": "POST",
    "hangup_url": "https://your-public-url/api/telephony/hangup?call_id=...",
    "machine_detection": "true"
  }'
```

---

## 3. Answer URL XML (`<Stream>`)

Both Plivo and Vobiz accept the exact same XML response from `answer_url`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Stream
    bidirectional="true"
    keepCallAlive="true"
    audioTrack="inbound"
    contentType="audio/x-mulaw;rate=8000"
    streamTimeout="600"
    extraHeaders="callId=123;sessionId=abc"
  >wss://your-public-url/ws/telephony/123</Stream>
</Response>
```

Key rules:
- `bidirectional="true"` and `keepCallAlive="true"` are required for two-way voice AI.
- Keep `audioTrack="inbound"` when `bidirectional="true"` (do not set `outbound` or `both`).
- `contentType` configures **inbound** caller audio (`audio/x-mulaw;rate=8000` or `audio/x-l16;rate=8000`). Outbound audio format is declared per `playAudio` message.

---

## 4. Bidirectional WebSocket Protocol (Shared by Plivo & Vobiz)

### Carrier → BoliBoli (`start`, `media`, `playedStream`, `clearedAudio`, `dtmf`)

**`start`** (once on connect):
```json
{
  "event": "start",
  "sequenceNumber": 1,
  "start": {
    "callId": "12345678-1234-1234-1234-123456789abc",
    "streamId": "87654321-4321-4321-4321-cba987654321",
    "accountId": "MAXXXXXXXXXXXXXXXXXX",
    "tracks": ["inbound"],
    "mediaFormat": { "encoding": "audio/x-mulaw", "sampleRate": 8000 }
  },
  "extra_headers": "callId=123;sessionId=abc"
}
```

**`media`** (~50/sec, 20 ms chunks = 160 bytes for 8 kHz μ-law):
```json
{
  "event": "media",
  "sequenceNumber": 42,
  "streamId": "87654321-4321-4321-4321-cba987654321",
  "media": {
    "track": "inbound",
    "timestamp": "1705312200000",
    "chunk": 41,
    "payload": "<base64-raw-audio>"
  }
}
```

### BoliBoli → Carrier (`playAudio`, `clearAudio`, `checkpoint`)

**`playAudio`** (raw mono audio, NO WAV/MP3 headers; send in ~20 ms chunks for crisp barge-in):
```json
{
  "event": "playAudio",
  "media": {
    "contentType": "audio/x-mulaw",
    "sampleRate": 8000,
    "payload": "<base64-raw-audio>"
  }
}
```

**`clearAudio`** (immediate barge-in — flushes queued outbound audio):
```json
{
  "event": "clearAudio",
  "streamId": "87654321-4321-4321-4321-cba987654321"
}
```

**`checkpoint`** (marks end of an utterance; carrier replies with `playedStream` when finished):
```json
{
  "event": "checkpoint",
  "streamId": "87654321-4321-4321-4321-cba987654321",
  "name": "turn-1-end"
}
```

---

## 5. Official Doc Links

- **Plivo Audio Streaming Protocol:** https://plivo.com/docs/voice-agents/audio-streaming/concepts/audio-streaming-reference
- **Plivo `<Stream>` XML:** https://plivo.com/docs/voice/xml/the-stream-element
- **Plivo Make a Call API:** https://plivo.com/docs/voice/api/call/make-a-call
- **Vobiz WebSocket Streaming:** https://vobiz.ai/docs/integrations/websockets
- **Vobiz `<Stream>` XML & Events:** https://vobiz.ai/docs/xml/stream/stream-events
- **Vobiz Make an Outbound Call API:** https://vobiz.ai/docs/call/make-call
