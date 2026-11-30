"""Live mode: real phone calls to consenting test shops over Plivo.

For each shop: Plivo dials, answers into our <Stream>, and `pipeline.run_call` holds the
conversation. Alongside it, the call's listener takes each line in order: translates
it, pulls out prices and extra costs, saves the shop's own words as a clip, and shares
the best quote with the other calls so their agents can negotiate. It emits the same
events as SIM mode, so the app can't tell the difference.
"""

import asyncio
import logging
import re
import wave
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import get_args
from urllib.parse import parse_qs, urlparse

import aiohttp
from fastapi import APIRouter, Request, Response, WebSocket

from . import sarvam
from .coordinator import ANCHOR_STEP, Search, index_first
from .models import (
    AnchorUsed,
    CallEnded,
    CallLine,
    CallStarted,
    CallStatus,
    Category,
    Cost,
    Fact,
    Intent,
    Language,
    QuoteHeard,
    SearchDone,
    Shop,
    Speaker,
)
from .settings import settings
from .store import Store

log = logging.getLogger("boliboli.live")

PLIVO_CALL = "https://api.plivo.com/v1/Account/{}/Call/"
PLIVO_TIMEOUT = aiohttp.ClientTimeout(total=15)
RATE = 8000  # phone audio, 16-bit mono
CLIP_SECONDS = 6
RING_SECONDS = 30
NO_ANSWER_AFTER = 45  # seconds, in case Plivo's hangup webhook never reaches us
SEARCH_LIMIT = 240  # seconds for the whole search
MAX_CALLS = 5  # numbers rung per search

CALLS: dict[str, "LiveCall"] = {}

# A line for the listener: (speaker, what was said, the shop's audio or the agent's English)
Line = tuple[Speaker, str, bytes | str | None]


CATEGORIES: tuple[Category, ...] = get_args(Category)


def test_shops(intent: Intent) -> list[Shop]:
    """The consenting numbers a search may call, from TEST_SHOPS.

    Each entry is phone:language:name, with an optional :category on the end
    ("+91…:hi:Comfort Stay PG:pg"). A tagged number only gets searches of its
    category; an untagged one gets every search.
    """
    shops = []
    for entry in filter(None, (e.strip() for e in settings.test_shops.split(","))):
        phone, language, name = (entry.split(":", 2) + ["", ""])[:3]
        head, _, tag = name.rpartition(":")
        if tag in CATEGORIES:
            name = head
            if tag != intent.category:
                continue
        lang: Language = language if language in sarvam.LANGUAGE_NAME else "hi"  # type: ignore[assignment]
        last4 = re.sub(r"\D", "", phone)[-4:]
        shops.append(
            Shop(
                id=f"test-{last4}",
                name=name or f"Shop {last4}",
                phone=phone,
                area=intent.area,
                language=lang,
            )
        )
    return shops[:MAX_CALLS]


def hangup_reason(cause: str) -> tuple[CallStatus, str]:
    """Plivo's HangupCauseName, for a call whose audio never connected."""
    c = cause.lower()
    if "busy" in c:
        return "busy", "Line busy. Not retrying."
    if "no answer" in c or "timeout" in c or "rejected" in c:
        return "switched_off", "No answer. Not retrying."
    if "normal" in c:
        return "done", "Picked up and hung up."
    return "switched_off", f"{cause or 'Call failed'}. Not retrying."


@dataclass(eq=False)
class LiveCall:
    call_id: str
    search: Search
    store: Store
    shop: Shop
    opener: tuple[str, str]
    session: aiohttp.ClientSession
    # The conversation, set by pipeline.run_call while the audio is connected
    nudge: Callable[[str], Awaitable[None]] | None = None
    stop: Callable[[], Awaitable[None]] | None = None
    plivo_uuid: str | None = None
    connected: bool = False
    ending: bool = False
    finished: bool = False
    pending_anchor: bool = False
    last_agent: str = ""
    last_vendor: str = ""
    # The language the agent is speaking now; follows the shop if it switches
    language: Language = "hi"
    # Lines sent to the app so far, so a line can be sent again with its English
    sent: int = 0
    # What we heard
    amount: int | None = None
    previous: int | None = None
    anchored_at: int | None = None
    costs: dict[str, Cost] = field(default_factory=dict)
    fact: Fact | None = None
    clips: int = 0
    lines: asyncio.Queue[Line | None] = field(default_factory=asyncio.Queue)
    audio: deque[bytes] = field(
        default_factory=lambda: deque(maxlen=500)
    )  # 10 s of 20 ms frames
    ended: asyncio.Event = field(default_factory=asyncio.Event)
    _watchdog: asyncio.Task[None] | None = None

    # ---- lifecycle

    def finish(self, status: CallStatus, reason: str | None = None) -> None:
        if self.finished:
            return
        self.finished = True
        if self._watchdog:
            self._watchdog.cancel()
        self.search.emit(CallEnded(call_id=self.call_id, status=status, reason=reason))
        self.ended.set()

    async def place(self) -> None:
        base = settings.public_url.rstrip("/")
        body = {
            "from": settings.plivo_from_number,
            "to": self.shop.phone,
            "answer_url": f"{base}/api/telephony/answer/{self.call_id}",
            "answer_method": "POST",
            "hangup_url": f"{base}/api/telephony/hangup/{self.call_id}",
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
                    log.error(
                        "call %s: Plivo refused: %s %s",
                        self.call_id,
                        r.status,
                        (await r.text())[:200],
                    )
                    self.finish(
                        "switched_off", f"Couldn't place the call ({r.status})."
                    )
                    return
        except (aiohttp.ClientError, TimeoutError) as e:
            log.exception("call %s: placing it failed", self.call_id)
            self.finish(
                "switched_off", f"Couldn't place the call ({type(e).__name__})."
            )
            return
        self._watchdog = asyncio.create_task(self._no_answer())

    async def _no_answer(self) -> None:
        await asyncio.sleep(NO_ANSWER_AFTER)
        if not self.connected:
            self.finish("switched_off", "No answer. Not retrying.")

    def hung_up(self, cause: str) -> None:
        """Plivo's hangup webhook. Only decides the outcome if the audio never connected."""
        if not self.connected:
            self.finish(*hangup_reason(cause))

    async def hang_up_line(self) -> None:
        """Make sure the phone line is closed. A 404 just means it already is."""
        if not self.plivo_uuid:
            return
        try:
            async with self.session.delete(
                f"{PLIVO_CALL.format(settings.plivo_auth_id)}{self.plivo_uuid}/",
                auth=self._auth(),
                timeout=PLIVO_TIMEOUT,
            ):
                pass
        except (aiohttp.ClientError, TimeoutError):
            log.warning("call %s: couldn't confirm the hang-up", self.call_id)

    @staticmethod
    def _auth() -> aiohttp.BasicAuth:
        return aiohttp.BasicAuth(settings.plivo_auth_id, settings.plivo_auth_token)

    # ---- what was said

    def __post_init__(self) -> None:
        self.language = self.shop.language

    def say(
        self, speaker: Speaker, said: str, said_en: str, n: int | None = None
    ) -> int:
        """Sends a line to the app. Sending it again with the same `n` replaces it."""
        if n is None:
            n, self.sent = self.sent, self.sent + 1
        self.search.emit(
            CallLine(
                call_id=self.call_id, speaker=speaker, said=said, said_en=said_en, n=n
            )
        )
        return n

    def vendor_audio(self) -> bytes:
        return b"".join(self.audio)[-CLIP_SECONDS * RATE * 2 :]

    async def listen(self) -> None:
        """Takes lines in order, so a quote never shows up before the words that said it."""
        while (line := await self.lines.get()) is not None:
            speaker, said, extra = line
            try:
                if speaker == "vendor":
                    await self.vendor_line(
                        said, extra if isinstance(extra, bytes) else b""
                    )
                else:
                    await self.agent_line(
                        said, extra if isinstance(extra, str) else None
                    )
            except Exception:  # one bad line must never end the call's transcript
                log.exception(
                    "call %s: couldn't handle a %s line", self.call_id, speaker
                )

    async def agent_line(self, said: str, said_en: str | None) -> None:
        if said_en is not None or self.language == "en":
            self.say("agent", said, said_en or said)
            return
        n = self.say("agent", said, said)  # on screen now, in English a moment later
        try:
            said_en = await sarvam.translate(self.session, said)
        except (aiohttp.ClientError, TimeoutError, sarvam.SarvamBusy):
            log.warning("call %s: couldn't translate an agent line", self.call_id)
            return
        self.say("agent", said, said_en, n)

    async def vendor_line(self, said: str, pcm: bytes) -> None:
        n = self.say("vendor", said, said)  # on screen now, in English a moment later
        try:
            heard = await sarvam.hear(
                self.session,
                self.search.intent,
                said,
                caller_said=self.last_agent,
                price_so_far=self.amount,
                shop_said_before=self.last_vendor,
            )
        except (aiohttp.ClientError, TimeoutError, sarvam.SarvamBusy):
            log.warning(
                "call %s: couldn't read a shop line; showing it untranslated",
                self.call_id,
            )
            heard = sarvam.Heard(en=said)
        self.last_vendor = said
        if heard.en != said:
            self.say("vendor", said, heard.en, n)
        await self.record(heard, said, pcm)

    async def record(self, heard: sarvam.Heard, said: str, pcm: bytes) -> None:
        """A new price makes a new fact with its own clip; new costs update the last fact."""
        before = dict(self.costs)
        self.costs.update(
            {
                c.label: Cost(label=c.label, amount=c.amount, note=c.note)
                for c in heard.costs
            }
        )
        new_price = heard.amount is not None and heard.amount != self.amount
        if new_price:
            clip_url, fact_said, fact_en = self.save_clip(pcm), said, heard.en
            self.previous, self.amount = self.amount, heard.amount
        elif self.fact and self.costs != before:
            clip_url, fact_said, fact_en = (
                self.fact.clip_url,
                self.fact.said,
                self.fact.said_en,
            )
        else:
            return
        assert self.amount is not None
        self.fact = Fact(
            shop=self.shop,
            category=self.search.intent.category,
            amount=self.amount,
            costs=list(self.costs.values()),
            clip_url=clip_url,
            said=fact_said,
            said_en=fact_en,
            verified_at=datetime.now(UTC),
        )
        self.store.save_fact(self.fact)
        self.search.report_quote(self.call_id, self.amount)
        self.search.emit(
            QuoteHeard(call_id=self.call_id, fact=self.fact, previous=self.previous)
        )
        if new_price:
            await share_best(self.search)

    def save_clip(self, pcm: bytes) -> str:
        self.clips += 1
        name = f"{self.call_id}-{self.clips}.wav"
        with wave.open(str(settings.data_dir / "clips" / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        return f"/clips/live/{name}"

    # ---- negotiation

    def can_anchor(self, best_amount: int, best_call_id: str) -> bool:
        return (
            self.call_id != best_call_id
            and self.nudge is not None
            and not (self.finished or self.ending)
            and self.amount is not None
            and self.amount > best_amount
            and self.anchored_at != best_amount
        )

    async def anchor(self, best_amount: int, source_call_id: str) -> None:
        assert self.nudge is not None
        ask = best_amount - ANCHOR_STEP
        self.anchored_at, self.pending_anchor = best_amount, True
        self.search.emit(
            AnchorUsed(
                call_id=self.call_id,
                anchor=best_amount,
                ask=ask,
                source_call_id=source_call_id,
            )
        )
        await self.nudge(
            f"[note] Another shop nearby quoted ₹{best_amount:,}. "
            f"Tell them that politely and ask if they can do ₹{ask:,}."
        )


async def share_best(search: Search) -> None:
    """After any new price: every other connected call that is higher hears the best one, once."""
    if (best := search.best) is None:
        return
    for call in list(CALLS.values()):
        if call.search is search and call.can_anchor(best.amount, best.call_id):
            await call.anchor(best.amount, best.call_id)


async def run_search(search: Search, store: Store) -> None:
    intent = search.intent
    shops = index_first(
        search,
        store,
        test_shops(intent),
        recall_indexed=settings.ask_cooldown_hours == 0,
    )
    async with aiohttp.ClientSession() as session:
        languages = sorted({s.language for s in shops})
        openers = dict(
            zip(
                languages,
                await asyncio.gather(
                    *(sarvam.make_opener(session, intent, lang) for lang in languages)
                ),
                strict=True,
            )
        )
        calls = [
            LiveCall(
                f"{search.id}-{i}", search, store, shop, openers[shop.language], session
            )
            for i, shop in enumerate(shops)
        ]
        for call in calls:
            CALLS[call.call_id] = call
            search.emit(CallStarted(call_id=call.call_id, shop=call.shop))
            store.record_ask(call.shop.phone, intent.category, call.shop.area)
        try:
            await asyncio.gather(*(c.place() for c in calls))
            async with asyncio.timeout(SEARCH_LIMIT):
                await asyncio.gather(*(c.ended.wait() for c in calls))
        except TimeoutError:
            log.warning(
                "search %s: out of time, ending the calls still open", search.id
            )
            for c in calls:
                if c.stop:
                    await c.stop()
            await asyncio.wait(
                [asyncio.create_task(c.ended.wait()) for c in calls], timeout=10
            )
            for c in calls:
                c.finish("done", "Out of time.")
        finally:
            for c in calls:
                CALLS.pop(c.call_id, None)
    search.emit(SearchDone(best_call_id=search.best.call_id if search.best else None))


# ---- Plivo webhooks and the call audio ----------------------------------------

router = APIRouter(include_in_schema=False)
HANGUP_XML = '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>'


def answer_xml(call_id: str) -> str:
    call = CALLS.get(call_id)
    if call is None or call.finished or call.connected:
        return HANGUP_XML  # never leave a stranger on a silent line
    host = urlparse(settings.public_url).netloc
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response>'
        '<Stream bidirectional="true" keepCallAlive="true" '
        'contentType="audio/x-mulaw;rate=8000" streamTimeout="600">'
        f"wss://{host}/ws/telephony/{call_id}</Stream></Response>"
    )


@router.post("/api/telephony/answer/{call_id}")
def telephony_answer(call_id: str) -> Response:
    return Response(answer_xml(call_id), media_type="application/xml")


@router.post("/api/telephony/hangup/{call_id}")
async def telephony_hangup(call_id: str, request: Request) -> Response:
    if call := CALLS.get(call_id):
        form = parse_qs((await request.body()).decode())
        call.hung_up(
            (form.get("HangupCauseName") or form.get("HangupCause") or [""])[0]
        )
    return Response(status_code=204)


@router.websocket("/ws/telephony/{call_id}")
async def telephony_stream(ws: WebSocket, call_id: str) -> None:
    await ws.accept()
    call = CALLS.get(call_id)
    if call is None or call.finished or call.connected:
        await ws.close()
        return
    call.connected = True
    listener = asyncio.create_task(call.listen())
    status: CallStatus = "done"
    reason = None
    try:
        from .pipeline import run_call  # Pipecat loads only when a call connects

        await run_call(ws, call)
    except Exception:
        log.exception("call %s: the conversation failed", call_id)
        reason = "The call dropped."
    finally:
        try:
            await call.hang_up_line()
            await call.lines.put(None)
            await listener
        except Exception:
            log.exception("call %s: cleanup failed", call_id)
        finally:
            call.finish(
                status, reason
            )  # the card and the search always learn the call ended
