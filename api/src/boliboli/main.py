import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import aiohttp
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, TypeAdapter

from . import discovery, phone, sarvam, scripted
from .models import (
    Language,
    Message,
    ThreadCreate,
    ThreadCreated,
    ThreadEvent,
)
from .settings import settings
from .store import Store
from .threads import Busy, Runner

SIM_CLIPS = Path(__file__).parent / "sim_clips"
LIVE_CLIPS = settings.data_dir / "clips"
LIVE_CLIPS.mkdir(parents=True, exist_ok=True)
EVENT = TypeAdapter(ThreadEvent)
log = logging.getLogger("boliboli")
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

store = Store(
    # Scripted calls never mix into what real shops said
    settings.data_dir / f"boliboli-{'sim' if settings.simulated else 'live'}.db",
    ask_cooldown=timedelta(hours=settings.ask_cooldown_hours),
)
if settings.simulated:
    # Scripted shops and the rule-based master agent: no keys, no network
    _scripted = scripted.Scripted()
    runner = Runner(store, _scripted, _scripted, ai=False)
else:
    runner = Runner(store, discovery.MapsFinder(store), phone.PhoneDialer(), ai=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.simulated:
        store.reset()  # every start gives the same demo; live data is kept
        if settings.mode == "live":
            log.warning(
                "MODE=live but %s missing: calls are simulated",
                ", ".join(settings.missing_live_keys()),
            )
    yield


app = FastAPI(title="BoliBoli API", version="0.2.0", lifespan=lifespan)
app.include_router(phone.router)
app.mount("/clips/live", StaticFiles(directory=LIVE_CLIPS), name="live-clips")
app.mount("/clips", StaticFiles(directory=SIM_CLIPS), name="clips")


class Health(BaseModel):
    ok: bool
    mode: str
    missing_keys: list[str]
    # Whether /api/transcribe works: it needs Sarvam's key, in either mode
    transcribe: bool = False
    # Calls are scripted: SIM mode, or live mode with keys missing
    simulated: bool = True
    # Live mode looks shops up on Google Maps
    discovery: bool = False
    # Live mode phones the shops it finds, not just the test numbers
    dial_real_shops: bool = False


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
        mode=settings.mode,
        missing_keys=settings.missing_live_keys(),
        transcribe=bool(settings.sarvam_api_key),
        simulated=settings.simulated,
        discovery=bool(settings.apify_token),
        dial_real_shops=settings.dial_real_shops,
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


# ---- Threads: one conversation, many turns ------------------------------------------


@app.post("/api/threads")
async def create_thread(body: ThreadCreate) -> ThreadCreated:
    """Starts a conversation with its first message. Follow it on /ws/threads/{id}."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Say or type what you need")
    return ThreadCreated(thread_id=runner.start(text).id)


@app.post("/api/threads/{thread_id}/messages")
async def post_message(thread_id: str, body: Message) -> Posted:
    """The customer's next message: an answer, a follow-up, or "try other shops"."""
    thread = runner.threads.get(thread_id)
    if thread is None:
        raise HTTPException(404, "Thread not found")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Say or type what you need")
    try:
        runner.post(thread, text)
    except Busy as e:
        raise HTTPException(409, "Still working on your last message") from e
    return Posted()


@app.get("/api/threads/schema")
def thread_event_schema() -> list[ThreadEvent]:
    """Never called by the app. Exposes the thread event types in OpenAPI for codegen."""
    return []


@app.post("/api/sim/reset")
def sim_reset() -> Health:
    if not settings.simulated:
        raise HTTPException(403, "Reset only exists in SIM mode; live data is kept.")
    store.reset()
    return health()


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
        while True:
            event = await queue.get()
            await ws.send_text(EVENT.dump_json(event).decode())

    sender = asyncio.create_task(pump())
    try:
        while True:
            await (
                ws.receive_text()
            )  # nothing is expected; this notices the client leaving
    except WebSocketDisconnect:
        pass
    finally:
        sender.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await sender
        thread.unsubscribe(queue)
