import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from datetime import timedelta

import aiohttp
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, TypeAdapter

from . import discovery, human, phone, sarvam
from .limits import TokenBuckets, visitor
from .models import (
    Language,
    Message,
    ThreadCreate,
    ThreadCreated,
    ThreadEvent,
    Ticket,
)
from .settings import settings
from .store import Store
from .threads import Busy, Full, Runner

CLIPS = settings.data_dir / "clips"  # one WAV per call
CLIPS.mkdir(parents=True, exist_ok=True)
EVENT = TypeAdapter(ThreadEvent)
log = logging.getLogger("boliboli")
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

store = Store(
    settings.data_dir / "boliboli.db",
    ask_cooldown=timedelta(hours=settings.ask_cooldown_hours),
)
runner = Runner(store, discovery.MapsFinder(store), phone.PhoneDialer())
KEYS_NOT_SET = "API keys not set"
BUSY_NOW = "BoliBoli is on the phone for other people right now. Try again in a minute."
TOO_MANY = (
    "That's a lot of requests from you in a short time. Try again in a few minutes."
)
# New chats per visitor: five at once, then one more every two minutes
new_chats = TokenBuckets(capacity=5, refill_seconds=120)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if missing := settings.missing_keys():
        # Names only, never values. The app still starts and shows its home screen.
        log.warning("%s: missing %s", KEYS_NOT_SET, ", ".join(missing))
    watch = asyncio.create_task(runner.watch())
    try:
        yield
    finally:
        watch.cancel()
        # Shutting down mid-call: stop every turn (each hangs up its own calls),
        # then close any line that is somehow still open
        await runner.shutdown()
        await phone.hang_up_all()


app = FastAPI(title="BoliBoli API", version="0.2.0", lifespan=lifespan)
app.include_router(phone.router)
app.mount("/clips/live", StaticFiles(directory=CLIPS), name="clips")


class Health(BaseModel):
    ok: bool
    # Every key needed to take a request is set. False: requests get a 503.
    ready: bool = False
    # Names of the keys still missing, never their values
    missing_keys: list[str]
    # Whether /api/transcribe works: it needs Sarvam's key
    transcribe: bool = False
    # Shops are looked up on Google Maps
    discovery: bool = False
    # The shops found are phoned, not just the test numbers
    dial_real_shops: bool = False
    # A visitor may switch a new chat to real calls
    real_calls: bool = False
    # How many consenting test numbers a test call goes to
    test_numbers: int = 0


class Heard(BaseModel):
    text: str
    language: Language | None = None


class Posted(BaseModel):
    ok: bool = True


MAX_REQUEST_AUDIO = 2_000_000  # bytes: about a minute of 16 kHz WAV


@app.get("/api/health")
def health() -> Health:
    return Health(
        ok=True,
        ready=settings.ready,
        missing_keys=settings.missing_keys(),
        transcribe=bool(settings.sarvam_api_key),
        discovery=bool(settings.apify_token),
        dial_real_shops=settings.dial_real_shops,
        real_calls=settings.real_calls,
        test_numbers=len([e for e in settings.test_shops.split(",") if e.strip()]),
    )


@app.post("/api/transcribe")
async def transcribe(request: Request) -> Heard:
    """The customer's spoken request, sent as a WAV body, in any Indian language."""
    if not settings.sarvam_api_key:
        raise HTTPException(503, "Transcription needs SARVAM_API_KEY")
    audio = await request.body()
    if not audio or len(audio) > MAX_REQUEST_AUDIO:
        raise HTTPException(413, "Send up to a minute of WAV audio")
    try:
        async with aiohttp.ClientSession() as session:
            text, language = await sarvam.transcribe(session, audio)
    except (aiohttp.ClientError, TimeoutError, sarvam.SarvamBusy) as e:
        log.warning("transcription failed: %s", e)
        raise HTTPException(502, "Couldn't hear that. Try again.") from e
    return Heard(text=text, language=language)


@app.get("/api/ticket")
def ticket() -> Ticket:
    """Proof of a few seconds on the page, sent back with a request for real calls."""
    return Ticket(ticket=human.issue())


# ---- Threads: one conversation, many turns ------------------------------------------


def _need_keys() -> None:
    """Without keys nothing can be phoned: say so, rather than pretend."""
    if not settings.ready:
        raise HTTPException(503, KEYS_NOT_SET)


@app.post("/api/threads")
async def create_thread(body: ThreadCreate, request: Request) -> ThreadCreated:
    """Starts a conversation with its first message. Follow it on /ws/threads/{id}."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Say or type what you need")
    _need_keys()
    if body.real and not settings.real_calls:
        raise HTTPException(403, "Real calls are switched off here. Try test calls.")
    if body.real and not human.old_enough(body.ticket):
        raise HTTPException(403, "Give it a few seconds on the page, then try again.")
    if not new_chats.take(visitor(request)):
        raise HTTPException(429, TOO_MANY)
    try:
        return ThreadCreated(thread_id=runner.start(text, body.real).id)
    except Full as e:
        raise HTTPException(429, BUSY_NOW) from e


@app.post("/api/threads/{thread_id}/messages")
async def post_message(thread_id: str, body: Message) -> Posted:
    """The customer's next message: an answer, a follow-up, or "try other shops"."""
    thread = runner.threads.get(thread_id)
    if thread is None:
        raise HTTPException(404, "Thread not found")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Say or type what you need")
    _need_keys()
    try:
        runner.post(thread, text)
    except Busy as e:
        raise HTTPException(409, "Still working on your last message") from e
    except Full as e:
        raise HTTPException(429, BUSY_NOW) from e
    return Posted()


@app.post("/api/threads/{thread_id}/stop")
async def stop_turn(thread_id: str) -> Posted:
    """Stops the turn in progress: its calls are hung up, nothing more is dialled."""
    thread = runner.threads.get(thread_id)
    if thread is None:
        raise HTTPException(404, "Thread not found")
    runner.stop(thread)
    return Posted()


@app.get("/api/threads/schema")
def thread_event_schema() -> list[ThreadEvent]:
    """Never called by the app. Exposes the thread event types in OpenAPI for codegen."""
    return []


@app.websocket("/ws/threads/{thread_id}")
async def thread_events(ws: WebSocket, thread_id: str) -> None:
    """Everything on the thread so far, then each new event, across turns."""
    await (
        ws.accept()
    )  # accept first: a close before accept reaches the browser as HTTP 403
    thread = runner.threads.get(thread_id)
    if thread is None:
        await ws.close(code=4404, reason="Thread not found")
        return
    queue = thread.subscribe()

    async def pump() -> None:
        while (event := await queue.get()) is not None:
            await ws.send_text(EVENT.dump_json(event).decode())
        # This viewer fell too far behind and was dropped: it can connect again
        await ws.close(code=1013, reason="Too far behind")

    sender = asyncio.create_task(pump())
    try:
        while True:
            await (
                ws.receive_text()
            )  # nothing is expected; this notices the client leaving
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client left, or we closed a viewer that fell behind
    finally:
        sender.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await sender
        thread.unsubscribe(queue)
