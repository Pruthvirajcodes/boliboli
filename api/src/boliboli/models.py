"""Shared contract between the API and the web app.

These Pydantic models are the source of truth. The web app's TypeScript types
are generated from the OpenAPI schema (`./scripts/gen-types.sh`).
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Language = Literal["kn", "hi", "ta", "en"]
Category = Literal["pg", "medicine", "lab", "other"]
Speaker = Literal["agent", "vendor"]
CallStatus = Literal["dialing", "live", "done", "busy", "switched_off", "callback"]


class Intent(BaseModel):
    text: str
    category: Category
    area: str
    budget: int | None = None
    needs: list[str] = []


class Shop(BaseModel):
    id: str
    name: str
    phone: str
    area: str
    language: Language


class Cost(BaseModel):
    label: str
    amount: int
    note: str | None = None


class Fact(BaseModel):
    """A price, stock or slot a vendor said out loud, with the clip as proof."""

    shop: Shop
    category: Category
    amount: int
    costs: list[Cost] = []
    clip_url: str
    said: str
    said_en: str
    verified_at: datetime


class SearchRequest(BaseModel):
    intent: Intent


class SearchCreated(BaseModel):
    search_id: str


# ---- Live events, streamed over /ws/searches/{search_id} ----


class IndexHit(BaseModel):
    type: Literal["index_hit"] = "index_hit"
    fact: Fact


class CallStarted(BaseModel):
    type: Literal["call_started"] = "call_started"
    call_id: str
    shop: Shop


class CallLine(BaseModel):
    type: Literal["line"] = "line"
    call_id: str
    speaker: Speaker
    said: str
    said_en: str


class QuoteHeard(BaseModel):
    type: Literal["quote"] = "quote"
    call_id: str
    fact: Fact
    previous: int | None = None


class AnchorUsed(BaseModel):
    type: Literal["anchor"] = "anchor"
    call_id: str
    anchor: int
    ask: int
    source_call_id: str


class CallEnded(BaseModel):
    type: Literal["call_ended"] = "call_ended"
    call_id: str
    status: CallStatus
    reason: str | None = None


class SearchDone(BaseModel):
    type: Literal["done"] = "done"
    best_call_id: str | None = None


Event = Annotated[
    IndexHit
    | CallStarted
    | CallLine
    | QuoteHeard
    | AnchorUsed
    | CallEnded
    | SearchDone,
    Field(discriminator="type"),
]
