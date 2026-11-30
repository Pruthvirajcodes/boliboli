"""Conversations. A thread holds everything said and done in one chat; the master
agent runs each customer message as a turn: ask, phone shops in rounds, answer.

Call workers (scripted in SIM mode, Pipecat over Plivo in live mode) sit behind
`Dialer`; where shops come from sits behind `Finder`. Calls never hear about each
other: one shop's price is never used on another shop.
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Literal, Protocol

from .models import Brief, CallRecord, CallSummary, Shop, ThreadEvent, TurnDone

Role = Literal["customer", "master"]


@dataclass
class Thread:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    events: list[ThreadEvent] = field(default_factory=list)
    # The number of the turn in progress (or the last one); the first message is turn 1
    turn: int = 0
    # A turn is running: new messages are refused until it ends
    busy: bool = False
    # The master's last message was a question the customer hasn't answered yet
    waiting: bool = False
    brief: Brief | None = None
    # Every call placed in this thread, by call id
    records: dict[str, CallRecord] = field(default_factory=dict)
    # The conversation between the customer and the master agent, in order
    said: list[tuple[Role, str]] = field(default_factory=list)
    # Shops found for the current request and not phoned yet
    shops_left: list[Shop] = field(default_factory=list)
    _subscribers: set[asyncio.Queue[ThreadEvent]] = field(default_factory=set)

    def emit(self, event: ThreadEvent) -> None:
        self.events.append(event)
        if isinstance(event, TurnDone):
            self.busy = False
        for queue in self._subscribers:
            queue.put_nowait(event)

    def subscribe(self) -> asyncio.Queue[ThreadEvent]:
        """Replays everything so far, then streams new events."""
        queue: asyncio.Queue[ThreadEvent] = asyncio.Queue()
        for event in self.events:
            queue.put_nowait(event)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[ThreadEvent]) -> None:
        self._subscribers.discard(queue)


@dataclass
class Found:
    """Shops to phone, and the master's honest line about where they came from
    ("Found 8 pharmacies near Indiranagar on Google Maps. Test mode: calling the
    test numbers instead.")."""

    shops: list[Shop]
    note: str = ""


class Finder(Protocol):
    async def find(self, brief: Brief) -> Found: ...


class Dialer(Protocol):
    async def call(
        self, thread: Thread, brief: Brief, record: CallRecord
    ) -> CallSummary:
        """Phones `record.shop` and holds the conversation.

        Emits CallConnected, CallLine and CallEnded on the thread as they happen, fills
        `record.lines`, `record.seconds` and `record.recording_url`, and returns the
        call's summary. The runner emits CallStarted before and CallSummarised after.
        Never raises: a call that fails comes back with outcome "failed".
        """
        ...
