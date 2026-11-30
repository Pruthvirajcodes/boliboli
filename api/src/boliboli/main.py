import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, TypeAdapter

from . import sim
from .coordinator import Coordinator
from .intent import parse_intent
from .models import Event, Intent, SearchCreated, SearchDone, SearchRequest
from .settings import settings
from .store import Store

CLIPS = Path(__file__).parent / "sim_clips"
EVENT = TypeAdapter(Event)

store = Store()
coordinator = Coordinator()
_tasks: set[asyncio.Task[None]] = set()


@asynccontextmanager
async def lifespan(_: FastAPI):
    sim.seed(store)
    yield


app = FastAPI(title="BoliBoli API", version="0.1.0", lifespan=lifespan)
app.mount("/clips", StaticFiles(directory=CLIPS), name="clips")


class Health(BaseModel):
    ok: bool
    mode: str
    missing_keys: list[str]


class IntentRequest(BaseModel):
    text: str


@app.get("/api/health")
def health() -> Health:
    return Health(
        ok=True, mode=settings.mode, missing_keys=settings.missing_live_keys()
    )


@app.post("/api/intent")
def intent(body: IntentRequest) -> Intent:
    return parse_intent(body.text)


@app.post("/api/searches")
async def create_search(body: SearchRequest) -> SearchCreated:
    search = coordinator.create(body.intent)
    task = asyncio.create_task(sim.run_search(search, store))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return SearchCreated(search_id=search.id)


@app.get("/api/events/schema")
def event_schema() -> list[Event]:
    """Never called by the app. Exposes the live event types in OpenAPI for codegen."""
    return []


@app.post("/api/sim/reset")
def sim_reset() -> Health:
    global store
    store = Store()
    sim.seed(store)
    return health()


@app.websocket("/ws/searches/{search_id}")
async def search_events(ws: WebSocket, search_id: str) -> None:
    search = coordinator.searches.get(search_id)
    if search is None:
        await ws.close(code=4404, reason="Search not found")
        return
    await ws.accept()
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
