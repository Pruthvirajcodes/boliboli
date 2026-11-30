"""Searches in flight. Each search hears every call and holds the best quote.

Call workers (scripted in SIM mode, Pipecat in live mode) report quotes here and
ask for an anchor before their next turn.
"""

import asyncio
import uuid
from dataclasses import dataclass, field

from .models import Event, IndexHit, Intent, SearchDone, Shop
from .store import Store

ANCHOR_STEP = 500  # ask this much below the best quote heard elsewhere


@dataclass
class Best:
    amount: int
    call_id: str


@dataclass
class Search:
    intent: Intent
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    events: list[Event] = field(default_factory=list)
    best: Best | None = None
    finished: bool = False
    _subscribers: set[asyncio.Queue[Event]] = field(default_factory=set)

    def emit(self, event: Event) -> None:
        self.events.append(event)
        if isinstance(event, SearchDone):
            self.finished = True
        for queue in self._subscribers:
            queue.put_nowait(event)

    def report_quote(self, call_id: str, amount: int) -> None:
        if self.best is None or amount < self.best.amount:
            self.best = Best(amount, call_id)

    def anchor_for(self, call_id: str, own_amount: int) -> Best | None:
        """The lower quote another call has heard, if there is one."""
        if self.best and self.best.call_id != call_id and self.best.amount < own_amount:
            return self.best
        return None

    def subscribe(self) -> asyncio.Queue[Event]:
        """Replays everything so far, then streams new events."""
        queue: asyncio.Queue[Event] = asyncio.Queue()
        for event in self.events:
            queue.put_nowait(event)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._subscribers.discard(queue)


def index_first(
    search: Search, store: Store, shops: list[Shop], *, recall_indexed: bool = False
) -> list[Shop]:
    """Answer from the public index first, then return the shops still worth calling.

    A shop is skipped if the index already has a fresh answer from it, or if its number
    was asked the same question within the cooldown. `recall_indexed` keeps indexed
    shops in, for rehearsals.
    """
    intent = search.intent
    for fact in store.fresh_facts(intent.category, intent.area, intent.budget):
        search.emit(IndexHit(fact=fact))
    indexed = {f.shop.id for f in store.fresh_facts(intent.category, intent.area, None)}
    return [
        s
        for s in shops
        if (recall_indexed or s.id not in indexed)
        and not store.asked_recently(s.phone, intent.category, s.area)
    ][:5]


class Coordinator:
    def __init__(self) -> None:
        self.searches: dict[str, Search] = {}

    def create(self, intent: Intent) -> Search:
        search = Search(intent)
        self.searches[search.id] = search
        return search

    def in_flight(self, intent: Intent) -> Search | None:
        """A running search for the same thing: join it instead of calling shops twice."""
        return next(
            (
                s
                for s in self.searches.values()
                if not s.finished
                and (s.intent.category, s.intent.area) == (intent.category, intent.area)
            ),
            None,
        )
