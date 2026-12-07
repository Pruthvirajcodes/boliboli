"""Real phone calls over Plivo.

For each call: Plivo dials, answers into our <Stream>, and `pipeline.run_call` holds
the conversation. Alongside it, the call's listener takes each line in order, shows it
at once and again with its English. When the call ends, Sarvam reads the whole
transcript and writes the summary.

Who gets dialled is decided before this module (see discovery): it phones the shop
it is handed and nothing else.
"""

import asyncio
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

import aiohttp
from fastapi import APIRouter, Request, Response, WebSocket

from . import sarvam
from .models import (
    Brief,
    CallConnected,
    CallEnded,
    CallLine,
    CallRecord,
    CallSummary,
    Language,
    Outcome,
    Shop,
    Speaker,
    TranscriptLine,
)
from .settings import settings
from .threads import Thread

log = logging.getLogger("boliboli.phone")

PLIVO_CALL = "https://api.plivo.com/v1/Account/{}/Call/"
# A call that hasn't been answered yet is cancelled by the id of the request that made it
PLIVO_REQUEST = "https://api.plivo.com/v1/Account/{}/Request/"
PLIVO_TIMEOUT = aiohttp.ClientTimeout(total=15)
RING_SECONDS = 30
NO_ANSWER_AFTER = 45  # seconds, in case Plivo's hangup webhook never reaches us
CALL_TIMEOUT = 230  # seconds for one call, ringing included

CALLS: dict[str, "LiveCall"] = {}

# A line for the listener: (speaker, what was said, its English if already known)
Line = tuple[Speaker, str, str | None]


def hangup_outcome(cause: str) -> tuple[Outcome, str]:
    """Plivo's HangupCauseName, for a call whose audio never connected."""
    c = cause.lower()
    if "busy" in c:
        return "busy", "Line busy"
    if "no answer" in c or "timeout" in c or "rejected" in c or "normal" in c:
        return "no_answer", "No answer"
    return "failed", "Couldn't place the call"


@dataclass(eq=False)
class LiveCall:
    call_id: str
    thread: Thread
    brief: Brief
    record: CallRecord
    shop: Shop
    opener: tuple[str, str]
    session: aiohttp.ClientSession
    # A secret in this call's webhook and audio URLs. Only Plivo is given it, so a
    # stranger who guesses a call id can't answer, end or listen in on the call.
    nonce: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    # Set by pipeline.run_call while the audio is connected
    stop: Callable[[], Awaitable[None]] | None = None
    # Plivo's id for our request to place the call: all we have until it is answered
    request_uuid: str | None = None
    # Plivo's id for the call itself, known once its audio stream connects
    plivo_uuid: str | None = None
    connected: bool = False
    connected_at: float | None = None
    ending: bool = False
    finished: bool = False
    # What the call agent reported when it hung up
    outcome: Outcome | None = None
    note: str | None = None
    # How the line ended, when the audio never connected
    line_outcome: Outcome | None = None
    recording_url: str | None = None
    # The language the agent is speaking now; follows the shop if it switches
    language: Language = "hi"
    lines: asyncio.Queue[Line | None] = field(default_factory=asyncio.Queue)
    ended: asyncio.Event = field(default_factory=asyncio.Event)
    _watchdog: asyncio.Task[None] | None = None

    def __post_init__(self) -> None:
        self.language = self.shop.language

    # ---- lifecycle

    def connect(self) -> None:
        self.connected = True
        self.connected_at = time.monotonic()
        self.thread.emit(CallConnected(call_id=self.call_id))

    def finish(self, outcome: Outcome, reason: str | None = None) -> None:
        if self.finished:
            return
        self.finished = True
        if self._watchdog:
            self._watchdog.cancel()
        seconds = (
            round(time.monotonic() - self.connected_at) if self.connected_at else None
        )
        self.record.seconds = seconds
        self.record.recording_url = self.recording_url
        self.thread.emit(
            CallEnded(
                call_id=self.call_id,
                outcome=outcome,
                reason=reason,
                seconds=seconds,
                recording_url=self.recording_url,
            )
        )
        self.ended.set()

    async def await_recording(self) -> None:
        """The pipeline writes the WAV just after the call ends; give it a moment."""
        path = settings.data_dir / "clips" / f"{self.call_id}.wav"
        for _ in range(20):
            if self.recording_url or path.exists():
                break
            await asyncio.sleep(0.1)
        if path.exists():
            self.recording_url = f"/clips/live/{self.call_id}.wav"

    def fail(self, outcome: Outcome, reason: str) -> None:
        """The line ended before anyone spoke."""
        self.line_outcome = outcome
        self.finish(outcome, reason)

    async def place(self) -> None:
        base = settings.public_url.rstrip("/")
        body = {
            "from": settings.plivo_from_number,
            "to": self.shop.phone,
            "answer_url": f"{base}/api/telephony/answer/{self.call_id}/{self.nonce}",
            "answer_method": "POST",
            "hangup_url": f"{base}/api/telephony/hangup/{self.call_id}/{self.nonce}",
            "hangup_method": "POST",
            "ring_timeout": RING_SECONDS,
            "time_limit": 180,  # Plivo's own cap, above the pipeline's
        }
        try:
            async with self.session.post(
                PLIVO_CALL.format(settings.plivo_auth_id),
                json=body,
                auth=self._auth(),
                timeout=PLIVO_TIMEOUT,
            ) as r:
                if r.status >= 300:
                    log.error("call %s: Plivo refused: %s", self.call_id, r.status)
                    self.fail("failed", f"Couldn't place the call ({r.status})")
                    return
                self.request_uuid = await _request_uuid(r)
        except (aiohttp.ClientError, TimeoutError) as e:
            log.error("call %s: placing it failed: %s", self.call_id, type(e).__name__)
            self.fail("failed", "Couldn't place the call")
            return
        self._watchdog = asyncio.create_task(self._no_answer())

    async def _no_answer(self) -> None:
        await asyncio.sleep(NO_ANSWER_AFTER)
        if not self.connected:
            self.fail("no_answer", "No answer")

    def hung_up(self, cause: str) -> None:
        """Plivo's hangup webhook. Only decides the outcome if the audio never connected."""
        if not self.connected:
            self.fail(*hangup_outcome(cause))

    async def hang_up_now(self) -> None:
        """End the call from our side, whatever state it is in."""
        if self.stop:
            try:
                await self.stop()
            except Exception:
                log.exception("call %s: couldn't stop the conversation", self.call_id)
        await self.hang_up_line()

    async def hang_up_line(self) -> None:
        """Make sure the phone line is closed: the call if it was answered, or the
        request if it is still ringing. A 404 just means it already is."""
        account = settings.plivo_auth_id
        if self.plivo_uuid:
            url = f"{PLIVO_CALL.format(account)}{self.plivo_uuid}/"
        elif self.request_uuid:
            url = f"{PLIVO_REQUEST.format(account)}{self.request_uuid}/"
        else:
            return
        try:
            async with self.session.delete(
                url, auth=self._auth(), timeout=PLIVO_TIMEOUT
            ):
                pass
        except (aiohttp.ClientError, TimeoutError):
            log.warning("call %s: couldn't confirm the hang-up", self.call_id)

    @staticmethod
    def _auth() -> aiohttp.BasicAuth:
        return aiohttp.BasicAuth(settings.plivo_auth_id, settings.plivo_auth_token)

    # ---- what was said

    def say(
        self, speaker: Speaker, said: str, said_en: str, n: int | None = None
    ) -> int:
        """Sends a line to the app and keeps it on the record. Sending it again with
        the same `n` replaces it, here and in the app."""
        line = TranscriptLine(speaker=speaker, said=said, said_en=said_en)
        if n is None:
            n = len(self.record.lines)
            self.record.lines.append(line)
        else:
            self.record.lines[n] = line
        self.thread.emit(
            CallLine(
                call_id=self.call_id, speaker=speaker, said=said, said_en=said_en, n=n
            )
        )
        return n

    async def listen(self) -> None:
        """Takes lines in order: each shows at once, then again with its English."""
        while (line := await self.lines.get()) is not None:
            speaker, said, said_en = line
            try:
                await self.heard(speaker, said, said_en)
            except Exception:  # one bad line must never end the call's transcript
                log.exception(
                    "call %s: couldn't handle a %s line", self.call_id, speaker
                )

    async def heard(self, speaker: Speaker, said: str, said_en: str | None) -> None:
        if said_en is not None:
            self.say(speaker, said, said_en)
            return
        n = self.say(speaker, said, said)  # on screen now, in English a moment later
        if not any(ord(ch) > 0x2FF for ch in said):
            return  # already in Latin script: nothing to translate
        try:
            english = await sarvam.translate(self.session, said)
        except (aiohttp.ClientError, TimeoutError, sarvam.SarvamBusy):
            log.warning("call %s: couldn't translate a line", self.call_id)
            return
        if english and english != said:
            self.say(speaker, said, english, n)


async def hang_up_all() -> None:
    """On shutdown: no shopkeeper is left on a line the app has walked away from."""
    calls = [c for c in CALLS.values() if not c.finished]
    if not calls:
        return
    log.warning("hanging up %s open calls", len(calls))
    async with aiohttp.ClientSession() as session:
        for call in calls:
            call.session = session  # the call's own may already be closed
        await asyncio.gather(*(c.hang_up_now() for c in calls), return_exceptions=True)
    for call in calls:
        call.finish(call.outcome or "failed", "Stopped")


async def _request_uuid(reply: aiohttp.ClientResponse) -> str | None:
    """The id in Plivo's reply to "make a call", if it sent one we can read."""
    try:
        data = await reply.json(content_type=None)
    except (ValueError, aiohttp.ClientError):
        return None
    value = data.get("request_uuid") if isinstance(data, dict) else None
    if isinstance(value, list):  # one id per number dialled; we dial one
        value = value[0] if value else None
    return value if isinstance(value, str) and value else None


LINE_HEADLINE: dict[Outcome, str] = {
    "busy": "Line busy",
    "no_answer": "No answer",
    "failed": "Couldn't place the call",
}


class PhoneDialer:
    """Phones one shop and comes back with what the call came to."""

    async def call(
        self, thread: Thread, brief: Brief, record: CallRecord
    ) -> CallSummary:
        try:
            async with aiohttp.ClientSession() as session:
                return await self._call(session, thread, brief, record)
        except Exception:
            log.exception("call %s failed", record.call_id)
            return sarvam.fallback_summary("failed")

    async def _call(
        self,
        session: aiohttp.ClientSession,
        thread: Thread,
        brief: Brief,
        record: CallRecord,
    ) -> CallSummary:
        shop = record.shop
        opener = await sarvam.make_opener(session, brief, shop.language, record)
        call = LiveCall(record.call_id, thread, brief, record, shop, opener, session)
        CALLS[call.call_id] = call
        try:
            await call.place()
            try:
                async with asyncio.timeout(CALL_TIMEOUT):
                    await call.ended.wait()
            except TimeoutError:
                log.warning("call %s: out of time, ending it", call.call_id)
                if call.stop:
                    await call.stop()
                await call.hang_up_line()
                try:
                    async with asyncio.timeout(10):
                        await call.ended.wait()
                except TimeoutError:
                    call.finish(call.outcome or "failed", "Out of time")
        except asyncio.CancelledError:
            # The customer stopped, left, or the app is shutting down: never leave a
            # shopkeeper on the line with nobody listening
            await call.hang_up_now()
            call.finish(call.outcome or "failed", "Stopped")
            raise
        finally:
            CALLS.pop(call.call_id, None)
            if not call.finished:  # never leave the card open
                call.finish("failed", "The call dropped")
        if not call.connected:
            # Nobody picked up, or we gave up waiting: make sure it stops ringing
            await call.hang_up_line()
        if not call.connected or not record.lines:
            outcome: Outcome = call.line_outcome or call.outcome or "failed"
            return CallSummary(
                outcome=outcome,
                headline=LINE_HEADLINE.get(outcome, sarvam.FALLBACK_HEADLINE[outcome]),
            )
        return await sarvam.summarise(
            session, brief, shop, record.lines, hint=call.outcome, note=call.note
        )


# ---- Plivo webhooks and the call audio ----------------------------------------

router = APIRouter(include_in_schema=False)
HANGUP_XML = '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>'


def known_call(call_id: str, nonce: str) -> "LiveCall | None":
    """The call a webhook or audio stream is for, if it carries that call's secret."""
    call = CALLS.get(call_id)
    if call is None or not secrets.compare_digest(call.nonce, nonce):
        return None
    return call


def answer_xml(call: "LiveCall") -> str:
    if call.finished or call.connected:
        return HANGUP_XML  # never leave a stranger on a silent line
    # Keep any sub-path (e.g. https://example.com/boliboli) so the stream finds the API too
    public = urlparse(settings.public_url.rstrip("/"))
    host = public.netloc + public.path
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response>'
        '<Stream bidirectional="true" keepCallAlive="true" '
        'contentType="audio/x-mulaw;rate=8000" streamTimeout="600">'
        f"wss://{host}/ws/telephony/{call.call_id}/{call.nonce}</Stream></Response>"
    )


@router.post("/api/telephony/answer/{call_id}/{nonce}")
def telephony_answer(call_id: str, nonce: str) -> Response:
    call = known_call(call_id, nonce)
    if call is None:
        return Response(status_code=404)  # Plivo hangs up a call it can't get XML for
    return Response(answer_xml(call), media_type="application/xml")


@router.post("/api/telephony/hangup/{call_id}/{nonce}")
async def telephony_hangup(call_id: str, nonce: str, request: Request) -> Response:
    call = known_call(call_id, nonce)
    if call is None:
        return Response(status_code=404)
    form = parse_qs((await request.body()).decode())
    call.hung_up((form.get("HangupCauseName") or form.get("HangupCause") or [""])[0])
    return Response(status_code=204)


@router.websocket("/ws/telephony/{call_id}/{nonce}")
async def telephony_stream(ws: WebSocket, call_id: str, nonce: str) -> None:
    await ws.accept()
    call = known_call(call_id, nonce)
    if call is None or call.finished or call.connected:
        await ws.close()
        return
    call.connect()
    listener = asyncio.create_task(call.listen())
    reason = None
    try:
        from .pipeline import run_call  # Pipecat loads only when a call connects

        await run_call(ws, call)
    except Exception:
        log.exception("call %s: the conversation failed", call_id)
        reason = "The call dropped"
    finally:
        try:
            await call.hang_up_line()
            await call.lines.put(None)
            await listener
            await call.await_recording()
        except Exception:
            log.exception("call %s: cleanup failed", call_id)
        finally:
            # The card and the thread always learn the call ended
            call.finish(call.outcome or "answered", reason)
