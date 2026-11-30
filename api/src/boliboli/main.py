import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import aiohttp
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, TypeAdapter

from . import live, sarvam, sim
from .coordinator import Coordinator, Search
from .intent import parse_intent
from .models import (
    Event,
    Intent,
    Language,
    SearchCreated,
    SearchDone,
    SearchRequest,
    ThreadEvent,
)
from .settings import settings
from .store import Store

SIM_CLIPS = Path(__file__).parent / "sim_clips"
LIVE_CLIPS = settings.data_dir / "clips"
LIVE_CLIPS.mkdir(parents=True, exist_ok=True)
EVENT = TypeAdapter(Event)
log = logging.getLogger("boliboli")
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

store = Store(
    settings.data_dir
    / f"boliboli-{settings.mode}.db",  # SIM never mixes into live data
    ask_cooldown=timedelta(hours=settings.ask_cooldown_hours),
)
coordinator = Coordinator()
_tasks: set[asyncio.Task[None]] = set()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.mode == "sim":
        _reset_sim()  # every start gives the same demo; live data is kept
    yield


app = FastAPI(title="BoliBoli API", version="0.1.0", lifespan=lifespan)
app.include_router(live.router)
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


class IntentRequest(BaseModel):
    text: str


class Heard(BaseModel):
    text: str
    language: Language | None = None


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


@app.post("/api/intent")
async def intent(body: IntentRequest) -> Intent:
    """The request read into a title and a call brief by Sarvam's model; rules without a key."""
    if not settings.sarvam_api_key:
        return parse_intent(body.text)
    async with aiohttp.ClientSession() as session:
        return await sarvam.plan(session, body.text)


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


@app.post("/api/searches")
async def create_search(body: SearchRequest) -> SearchCreated:
    if settings.mode == "live" and (missing := settings.missing_live_keys()):
        raise HTTPException(503, f"Live mode is missing: {', '.join(missing)}")
    if running := coordinator.in_flight(body.intent):
        return SearchCreated(search_id=running.id)  # join it: never call a shop twice
    search = coordinator.create(body.intent)
    runner = live.run_search if settings.mode == "live" else sim.run_search
    task = asyncio.create_task(_run(search, runner))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return SearchCreated(search_id=search.id)


async def _run(
    search: Search, runner: Callable[[Search, Store], Awaitable[None]]
) -> None:
    """Whatever happens inside a search, the app always gets its `done` event."""
    try:
        await runner(search, store)
    except Exception:
        log.exception("search %s failed", search.id)
    finally:
        if not search.finished:
            best = search.best.call_id if search.best else None
            search.emit(SearchDone(best_call_id=best))


@app.get("/api/events/schema")
def event_schema() -> list[Event]:
    """Never called by the app. Exposes the live event types in OpenAPI for codegen."""
    return []


@app.get("/api/threads/schema")
def thread_event_schema() -> list[ThreadEvent]:
    """Never called by the app. Exposes the thread event types in OpenAPI for codegen."""
    return []


def _reset_sim() -> None:
    store.reset()
    sim.seed(store)


@app.post("/api/sim/reset")
def sim_reset() -> Health:
    if settings.mode != "sim":
        raise HTTPException(403, "Reset only exists in SIM mode; live data is kept.")
    _reset_sim()
    return health()


@app.websocket("/ws/searches/{search_id}")
async def search_events(ws: WebSocket, search_id: str) -> None:
    await (
        ws.accept()
    )  # accept first: a close before accept reaches the browser as HTTP 403
    search = coordinator.searches.get(search_id)
    if search is None:
        await ws.close(code=4404, reason="Search not found")
        return
    queue = search.subscribe()
    try:
        while True:
            event = await queue.get()
            await ws.send_text(EVENT.dump_json(event).decode())
            if isinstance(event, SearchDone):
                break
        await ws.close()
    except WebSocketDisconnect:
        pass
    finally:
        search.unsubscribe(queue)
