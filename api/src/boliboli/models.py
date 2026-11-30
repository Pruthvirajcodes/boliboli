"""Shared contract between the API and the web app.

These Pydantic models are the source of truth. The web app's TypeScript types
are generated from the OpenAPI schema (`./scripts/gen-types.sh`).
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

# The languages Sarvam hears and speaks
Language = Literal["kn", "hi", "ta", "te", "ml", "mr", "bn", "gu", "pa", "od", "en"]
Category = Literal["pg", "medicine", "lab", "other"]
Speaker = Literal["agent", "vendor"]
CallStatus = Literal["dialing", "live", "done", "busy", "switched_off", "callback"]


class Intent(BaseModel):
    text: str
    category: Category
    area: str
    budget: int | None = None
    needs: list[str] = []
    # Written by the AI for this request; empty when it couldn't be reached
    title: str = ""
    # What the main price is, e.g. "price per strip"
    price_label: str = ""
    # The calling agent's brief: the main question, follow-ups, bargaining
    steps: list[str] = []


class Shop(BaseModel):
    id: str
    name: str
    phone: str
    area: str
    language: Language
    # Where we know it from: scripted (SIM), a consenting test number, or Google Maps
    source: Literal["sim", "test", "maps"] = "sim"
    rating: float | None = None
    address: str | None = None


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


# ---- A conversation: one thread, many turns --------------------------------------
#
# The customer says something; the master agent asks, phones shops in rounds, and
# answers. Everything it does is an event on the thread, streamed over
# /ws/threads/{thread_id} and replayed in full to anyone who connects later.

# How a call ended, in the words the app shows
Outcome = Literal[
    "answered",  # the shop answered what was asked
    "callback_later",  # "call after 5 pm"
    "not_owner",  # someone picked up who can't say; the owner isn't in
    "person_unavailable",  # the person who knows is away
    "not_available",  # out of stock, or they don't do this
    "needs_info",  # the shop asked something only the customer knows
    "wrong_number",
    "refused",  # didn't want to talk
    "busy",
    "voicemail",
    "ivr",  # a recorded menu, no person
    "no_answer",
    "failed",  # the call couldn't be placed or dropped
]
ChipKind = Literal["price", "slot", "stock", "yes_no", "eta", "text"]


class Chip(BaseModel):
    """The one thing worth showing at a glance: "₹13,500 / month", "In stock", "Sat 7:30 am"."""

    kind: ChipKind
    label: str


class Price(BaseModel):
    """A firm price the shop said, when there is one."""

    amount: int
    unit: str = ""


class CallSummary(BaseModel):
    """What one call came to, written by the AI from the whole transcript."""

    outcome: Outcome
    # One line: "₹13,500 a month, one room free from the 1st"
    headline: str
    # Plain lines, no labels: "Deposit 2 months", "Electricity extra"
    details: list[str] = []
    chip: Chip | None = None
    price: Price | None = None
    # needs_info: what the shop wanted to know
    question: str | None = None
    # callback_later: when they said to call, as they said it ("after 5 pm")
    callback_at: str | None = None


class ThreadCreate(BaseModel):
    text: str


class ThreadCreated(BaseModel):
    thread_id: str


class Message(BaseModel):
    text: str


class UserSaid(BaseModel):
    type: Literal["user"] = "user"
    turn: int
    text: str


class Understood(BaseModel):
    """The request as the master agent read it."""

    type: Literal["understood"] = "understood"
    turn: int
    # A short clean name for the request, for the list of past chats
    title: str
    # The customer's own words that matter most (place, budget, the thing), to emphasise
    emphasis: list[str] = []


class MasterSaid(BaseModel):
    """The master agent speaking in the thread.

    question: it needs something from the customer (the turn ends, waiting).
    thinking: a short honest note between steps ("2 of 3 only open Monday. Trying 3 more.").
    reply: an answer that needed no calls.
    """

    type: Literal["master"] = "master"
    turn: int
    kind: Literal["question", "thinking", "reply"]
    text: str
    questions: list[str] = []


class RoundStarted(BaseModel):
    type: Literal["round_started"] = "round_started"
    turn: int
    round: int
    calls: int


class CallConnected(BaseModel):
    type: Literal["call_connected"] = "call_connected"
    call_id: str


class CallSummarised(BaseModel):
    type: Literal["call_summary"] = "call_summary"
    call_id: str
    summary: CallSummary


class CachedResult(BaseModel):
    """An answer from an earlier call to this shop, reused instead of phoning again."""

    type: Literal["cached_result"] = "cached_result"
    turn: int
    id: str
    shop: Shop
    summary: CallSummary
    verified_at: datetime
    recording_url: str | None = None


class AnswerItem(BaseModel):
    """One shop in the final answer."""

    # The call (or cached result) this came from
    ref: str
    shop_name: str
    phone: str
    outcome: Outcome
    headline: str
    lines: list[str] = []
    chip: Chip | None = None


class Recommendation(BaseModel):
    ref: str
    shop_name: str
    reason: str


class Answer(BaseModel):
    """The master agent's answer for a turn, arranged the way it thinks best."""

    type: Literal["answer"] = "answer"
    turn: int
    lead: str
    recommendation: Recommendation | None = None
    items: list[AnswerItem] = []
    # Anything the customer should know or do next
    note: str | None = None


class TurnDone(BaseModel):
    """The master agent has finished with this message. `waiting`: it asked something."""

    type: Literal["done"] = "done"
    turn: int
    waiting: bool = False


# ---- What the master agent hands the call agent (never sent to the app) -----------


class QA(BaseModel):
    """Something the shop will likely ask, with the answer the agent may give."""

    q: str
    a: str


class Brief(BaseModel):
    """The call agent's brief for one request, written by the master agent."""

    # "Single room PG in HSR Layout under ₹14,000"
    title: str
    # The thing itself, normalised, for reusing earlier answers: "single room pg"
    item: str
    # Who to phone, as typed into Google Maps: "PG", "pharmacy"
    call: str
    area: str = ""
    city: str
    # The one thing to find out
    goal: str
    # Facts about the customer the agent may tell the shop
    known: list[str] = []
    shop_questions: list[QA] = []
    budget: int | None = None
    # never: don't mention it. if_asked: only when the shop asks. say_upfront: it helps
    # the shop answer ("around 14k, anything in that range?").
    budget_policy: Literal["never", "if_asked", "say_upfront"] = "if_asked"
    # Only when the customer explicitly asked us to bargain: ONE soft ask, no number
    bargain: bool = False
    # What counts as a complete answer
    complete_when: str = ""
    price_kind: Literal["fixed", "negotiable", "quote", "inspection"] = "negotiable"
    # How long an answer stays worth reusing
    reuse_hours: int = 168
    # The playbook scenario this came from
    scenario: str = ""
    emphasis: list[str] = []


class TranscriptLine(BaseModel):
    speaker: Speaker
    said: str
    said_en: str


class CallRecord(BaseModel):
    """One call the master agent placed, and what came of it."""

    call_id: str
    shop: Shop
    turn: int
    round: int
    callback: bool = False
    # callback: what the shop asked last time, and the answer to give now
    asked: str | None = None
    tell: str | None = None
    lines: list[TranscriptLine] = []
    summary: CallSummary | None = None
    recording_url: str | None = None
    seconds: int | None = None


# ---- Live events of the old search flow, streamed over /ws/searches/{search_id} ----


class IndexHit(BaseModel):
    type: Literal["index_hit"] = "index_hit"
    fact: Fact


class CallStarted(BaseModel):
    type: Literal["call_started"] = "call_started"
    call_id: str
    shop: Shop
    turn: int = 0
    round: int = 1
    # A second call to a shop phoned earlier, usually with an answer to its question
    callback: bool = False


class CallLine(BaseModel):
    type: Literal["line"] = "line"
    call_id: str
    speaker: Speaker
    said: str
    said_en: str
    # The line's place in its call. A line sent again with the same n replaces the
    # first one: it's shown as soon as it's heard and again once its English is ready.
    n: int | None = None


class QuoteHeard(BaseModel):
    type: Literal["quote"] = "quote"
    call_id: str
    fact: Fact


class CallEnded(BaseModel):
    type: Literal["call_ended"] = "call_ended"
    call_id: str
    status: CallStatus = "done"
    # How it ended as far as the phone line knows; the AI summary has the final word
    outcome: Outcome = "answered"
    reason: str | None = None
    # How long the shop was on the line
    seconds: int | None = None
    # The whole call as a WAV, when it was recorded
    recording_url: str | None = None


class SearchDone(BaseModel):
    type: Literal["done"] = "done"
    best_call_id: str | None = None


Event = Annotated[
    IndexHit | CallStarted | CallLine | QuoteHeard | CallEnded | SearchDone,
    Field(discriminator="type"),
]

ThreadEvent = Annotated[
    UserSaid
    | Understood
    | MasterSaid
    | RoundStarted
    | CallStarted
    | CallConnected
    | CallLine
    | CallEnded
    | CallSummarised
    | CachedResult
    | Answer
    | TurnDone,
    Field(discriminator="type"),
]
