"""Conversations. A thread holds everything said and done in one chat; the master
agent runs each customer message as a turn: ask, phone shops in rounds, answer.

Call workers (Pipecat over Plivo) sit behind `Dialer`; where shops come from sits
behind `Finder`. Calls never hear about each other: one shop's price is never used
on another shop.
"""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Literal, Protocol

import aiohttp

from . import master
from .models import (
    Brief,
    CachedResult,
    CallEnded,
    CallRecord,
    CallStarted,
    CallSummarised,
    CallSummary,
    MasterSaid,
    RoundStarted,
    Shop,
    ThreadEvent,
    TurnDone,
    Understood,
    UserSaid,
)
from .settings import settings
from .store import Store, item_key

log = logging.getLogger("boliboli.threads")

STOPPED = "Stopped. No more calls are being made."
ABANDONED_AFTER = 60  # seconds a running turn may go unwatched before it is stopped
SWEEP_EVERY = 10  # seconds
IDLE_FOR = 6 * 3600  # seconds a finished, unwatched thread is kept in memory
SUBSCRIBER_BACKLOG = 1000  # events a viewer may fall behind before it is dropped
MAX_CALLS = 12  # shops phoned for one customer message, across all its rounds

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
    # Phones the shops found on Google Maps; otherwise only the test numbers
    real: bool = False
    # The turn in which the current request began. A thread can move on to another
    # need; an answer covers every call made for the current one.
    request_turn: int = 1
    # The master has asked its up-front questions for the current request
    asked: bool = False
    # Every call placed in this thread, by call id
    records: dict[str, CallRecord] = field(default_factory=dict)
    # The conversation between the customer and the master agent, in order
    said: list[tuple[Role, str]] = field(default_factory=list)
    # Shops found for the current request and not phoned yet
    shops_left: list[Shop] = field(default_factory=list)
    # The turn in progress, so it can be stopped
    task: asyncio.Task[None] | None = field(default=None, repr=False)
    # When the last viewer left (monotonic seconds). None while someone is watching.
    unwatched_since: float | None = field(default_factory=time.monotonic)
    # When anything last happened here (monotonic seconds), for forgetting old chats
    touched: float = field(default_factory=time.monotonic)
    _subscribers: set[asyncio.Queue[ThreadEvent | None]] = field(default_factory=set)

    def emit(self, event: ThreadEvent) -> None:
        # Events go to every visitor: a test number never leaves the server
        if isinstance(event, CallStarted | CachedResult):
            event = event.model_copy(update={"shop": event.shop.public()})
        self.events.append(event)
        self.touched = time.monotonic()
        if isinstance(event, TurnDone):
            self.busy = False
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                self._drop(queue)

    def subscribe(self) -> asyncio.Queue[ThreadEvent | None]:
        """Replays everything so far, then streams new events. The queue is bounded:
        a viewer who stops reading is dropped (it gets None) rather than held in
        memory without limit."""
        queue: asyncio.Queue[ThreadEvent | None] = asyncio.Queue(
            maxsize=len(self.events) + SUBSCRIBER_BACKLOG
        )
        for event in self.events:
            queue.put_nowait(event)
        self._subscribers.add(queue)
        self.unwatched_since = None
        self.touched = time.monotonic()
        return queue

    def unsubscribe(self, queue: asyncio.Queue[ThreadEvent | None]) -> None:
        self._subscribers.discard(queue)
        if not self._subscribers:
            self.unwatched_since = time.monotonic()

    def _drop(self, queue: asyncio.Queue[ThreadEvent | None]) -> None:
        """A viewer too far behind: forget what it hadn't read and tell it to go."""
        while not queue.empty():
            queue.get_nowait()
        queue.put_nowait(None)
        self.unsubscribe(queue)

    @property
    def watched(self) -> bool:
        return bool(self._subscribers)


@dataclass
class Found:
    """Shops to phone, and the master's honest line about where they came from
    ("Found 8 pharmacies near Indiranagar on Google Maps. Test mode: calling the
    test numbers instead.")."""

    shops: list[Shop]
    note: str = ""


class Finder(Protocol):
    async def find(self, brief: Brief, real: bool | None = None) -> Found: ...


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


class Busy(Exception):
    """A turn is still running on this thread."""


class Full(Exception):
    """As many turns are running as the app allows."""


class Runner:
    """Runs each customer message as a turn of the master agent."""

    def __init__(self, store: Store, finder: Finder, dialer: Dialer) -> None:
        self.store, self.finder, self.dialer = store, finder, dialer
        self.threads: dict[str, Thread] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def running(self) -> int:
        return sum(1 for task in self._tasks if not task.done())

    def start(self, text: str, real: bool = False) -> Thread:
        if self.running() >= settings.max_running_turns:
            raise Full  # before a thread exists that would never get a turn
        thread = Thread(real=real or settings.dial_real_shops)
        self.threads[thread.id] = thread
        self.post(thread, text)
        return thread

    def post(self, thread: Thread, text: str) -> None:
        if thread.busy:
            raise Busy(thread.id)
        if self.running() >= settings.max_running_turns:
            raise Full
        thread.busy = True  # before the task starts, so a second message is refused
        if thread.unwatched_since is not None:
            thread.unwatched_since = time.monotonic()  # a moment to open the page
        task = thread.task = asyncio.create_task(self.run_turn(thread, text))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def stop(self, thread: Thread) -> bool:
        """Stops the turn in progress: its calls are hung up and nothing more is
        dialled. Returns whether there was a turn to stop."""
        task = thread.task
        if not thread.busy or task is None or task.done():
            return False
        task.cancel()
        return True

    async def shutdown(self) -> None:
        """Stops every turn and waits for each to hang up its calls."""
        tasks = [t for t in self._tasks if not t.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def sweep(self, now: float | None = None) -> None:
        """Stops turns nobody is watching any more (shops aren't phoned for a customer
        who closed the page) and forgets threads that have been idle for hours."""
        now = time.monotonic() if now is None else now
        for thread in list(self.threads.values()):
            left = thread.unwatched_since
            if thread.busy and left is not None and now - left > ABANDONED_AFTER:
                log.info("thread %s: nobody is watching, stopping its turn", thread.id)
                self.stop(thread)
            idle = not thread.busy and not thread.watched
            if idle and now - thread.touched > IDLE_FOR:
                # The app keeps its own copy of a finished chat; ours isn't needed
                del self.threads[thread.id]

    async def watch(self) -> None:
        """Runs for the life of the app."""
        while True:
            await asyncio.sleep(SWEEP_EVERY)
            try:
                self.sweep()
            except Exception:
                log.exception("the sweep failed")

    async def run_turn(self, thread: Thread, text: str) -> None:
        """Whatever happens inside a turn, the app always gets its `done` event."""
        thread.turn += 1
        thread.busy = True
        turn = thread.turn
        prior = list(thread.said)
        thread.emit(UserSaid(turn=turn, text=text))
        thread.said.append(("customer", text))
        waiting = False
        try:
            async with aiohttp.ClientSession() as session:
                waiting = await self._turn(thread, turn, prior, text, session)
        except asyncio.CancelledError:
            # Stopped by the customer, left unwatched, or the app is shutting down.
            # The calls have hung up by now: a cancelled dialer ends its line first.
            if (task := asyncio.current_task()) is not None:
                task.uncancel()
            self._close_calls(thread, turn)
            self._say(thread, turn, "thinking", STOPPED)
        except Exception:
            log.exception("thread %s: turn %s failed", thread.id, turn)
            self._say(
                thread,
                turn,
                "thinking",
                "Something went wrong on my side. Please try again.",
            )
        finally:
            thread.waiting = waiting
            thread.emit(TurnDone(turn=turn, waiting=waiting))

    def _close_calls(self, thread: Thread, turn: int) -> None:
        """After a stop, every call of the turn that has no summary gets one, so no
        card is left ringing."""
        ended = {e.call_id for e in thread.events if isinstance(e, CallEnded)}
        for record in thread.records.values():
            if record.turn != turn or record.summary is not None:
                continue
            if record.call_id not in ended:
                thread.emit(
                    CallEnded(call_id=record.call_id, outcome="failed", reason=STOPPED)
                )
            record.summary = CallSummary(outcome="failed", headline="Stopped")
            thread.emit(CallSummarised(call_id=record.call_id, summary=record.summary))

    # ---- one turn

    def _say(
        self,
        thread: Thread,
        turn: int,
        kind: Literal["question", "thinking", "reply"],
        text: str,
        questions: list[str] | None = None,
    ) -> None:
        questions = questions or []
        thread.emit(MasterSaid(turn=turn, kind=kind, text=text, questions=questions))
        thread.said.append(("master", " ".join([text, *questions]).strip()))

    def _record(
        self, thread: Thread, shop: Shop, turn: int, **extra: str | bool | None
    ) -> CallRecord:
        """A call about to be placed, registered at once so its webhooks can find it."""
        record = CallRecord.model_validate(
            {
                "call_id": f"{thread.id}-{len(thread.records)}",
                "shop": shop,
                "turn": turn,
                "round": 0,
                **extra,
            }
        )
        thread.records[record.call_id] = record
        return record

    def _callbacks(
        self,
        thread: Thread,
        turn: int,
        plans: list[master.CallbackPlan],
        called_back: set[str],
    ) -> list[CallRecord]:
        """The calls to place again. Whatever the master asks for, a shop is called
        back only if its last call ended on a question, and once per turn
        (`called_back` holds the numbers already called back in this turn)."""
        allowed = master.open_questions(list(thread.records.values()))
        out = []
        for plan in plans:
            old = allowed.get(plan.call_id)
            if old is None or old.shop.phone in called_back or not plan.tell.strip():
                continue
            called_back.add(old.shop.phone)
            out.append(
                self._record(
                    thread,
                    old.shop,
                    turn,
                    callback=True,
                    asked=old.summary.question if old.summary else None,
                    tell=plan.tell,
                )
            )
        return out

    async def _call(self, thread: Thread, brief: Brief, record: CallRecord) -> None:
        try:
            summary = await self.dialer.call(thread, brief, record)
        except Exception:
            log.exception("call %s failed", record.call_id)
            summary = CallSummary(outcome="failed", headline="The call failed.")
            thread.emit(
                CallEnded(
                    call_id=record.call_id, outcome="failed", reason="The call failed."
                )
            )
        record.summary = summary
        thread.emit(CallSummarised(call_id=record.call_id, summary=summary))
        try:
            self.store.save_result(brief, record)
        except Exception:  # a full disk must not lose the customer their answer
            log.exception("call %s: couldn't save the result", record.call_id)

    async def _turn(
        self,
        thread: Thread,
        turn: int,
        prior: list[tuple[Role, str]],
        text: str,
        session: aiohttp.ClientSession,
    ) -> bool:
        """Runs the turn. Returns whether it ended on a question to the customer."""
        cooldown = settings.ask_cooldown_hours > 0
        had_brief = thread.brief is not None
        read = await master.read(
            session,
            master.Context(
                said=prior,
                brief=thread.brief,
                records=[r for r in thread.records.values() if r.summary],
                waiting=thread.waiting,
                asked=thread.asked,
                known_items=self.store.recent_items(),
            ),
            text,
        )
        thread.waiting = False
        if read.brief:
            before = thread.brief
            if before is None or item_key(before.item) != item_key(read.brief.item):
                # A different need: earlier calls aren't its answer, and it may be
                # asked about once of its own
                thread.request_turn = turn
                thread.asked = False
            thread.brief = read.brief
            thread.emit(
                Understood(
                    turn=turn, title=read.brief.title, emphasis=read.brief.emphasis
                )
            )
        if read.action == "reply":
            self._say(thread, turn, "reply", read.say)
            return False
        if read.action == "ask":
            thread.asked = True
            self._say(
                thread, turn, "question", read.say or "Before I call:", read.questions
            )
            return True
        brief = thread.brief
        if brief is None:
            self._say(thread, turn, "reply", "Tell me what you need, and where.")
            return False

        called_back: set[str] = set()
        pending = self._callbacks(thread, turn, read.callbacks, called_back)
        callback_turn = bool(pending)
        more = read.more and had_brief

        # Answers from earlier calls come first, unless fresh ones were asked for
        cached: list[CachedResult] = []
        if not (callback_turn or read.fresh or more) and cooldown:
            cached = [
                c.model_copy(update={"turn": turn})
                for c in self.store.fresh_results(brief)
            ]
            for c in cached:
                thread.emit(c)
            answered = [c for c in cached if c.summary.outcome == "answered"]
            if len(answered) >= settings.calls_per_round:
                answer = await master.answer(session, brief, turn, [], cached)
                answer.note = (
                    "These are from earlier calls. Say 'call again' for fresh ones."
                )
                thread.emit(answer)
                thread.said.append(("master", answer.lead))
                return False

        # Who to phone
        if more:
            if not thread.shops_left:
                called = {r.shop.phone for r in thread.records.values()}
                found = await self.finder.find(brief, thread.real)
                thread.shops_left = [
                    s
                    for s in found.shops
                    # test numbers stand in for whichever shops come next
                    if (s.source == "test" or s.phone not in called)
                    # and a shop someone else just asked the same thing is left alone
                    and not (
                        cooldown and self.store.asked_recently(s.phone, brief.item)
                    )
                ]
            if not thread.shops_left:
                self._say(
                    thread,
                    turn,
                    "thinking",
                    "I've phoned every shop I found. Try a nearby area?",
                )
                return False
        elif not callback_turn:
            found = await self.finder.find(brief, thread.real)
            if found.note:
                self._say(thread, turn, "thinking", found.note)
            skip = set() if read.fresh else {c.shop.phone for c in cached}
            thread.shops_left = [
                s
                for s in found.shops
                if s.phone not in skip
                and (
                    read.fresh
                    or not cooldown
                    or not self.store.asked_recently(s.phone, brief.item)
                )
            ]

        # Rounds: phone a few, read what came back, decide
        placed: list[CallRecord] = []
        decision: master.Decision | None = None
        round_no = 0
        while round_no < master.MAX_ROUNDS and len(placed) < MAX_CALLS:
            batch, pending = pending[: MAX_CALLS - len(placed)], []
            room = min(
                settings.calls_per_round - len(batch),
                MAX_CALLS - len(placed) - len(batch),
            )
            if not (callback_turn and round_no == 0):
                while room > 0 and thread.shops_left:
                    batch.append(self._record(thread, thread.shops_left.pop(0), turn))
                    room -= 1
            if not batch:
                break
            round_no += 1
            thread.emit(RoundStarted(turn=turn, round=round_no, calls=len(batch)))
            for record in batch:
                record.round = round_no
                thread.emit(
                    CallStarted(
                        call_id=record.call_id,
                        shop=record.shop,
                        turn=turn,
                        round=round_no,
                        callback=record.callback,
                    )
                )
            await asyncio.gather(*(self._call(thread, brief, r) for r in batch))
            placed += batch
            decision = await master.decide(
                session, brief, placed, round_no, len(thread.shops_left)
            )
            capped = round_no >= master.MAX_ROUNDS or len(placed) >= MAX_CALLS
            if decision.finish or capped:
                break
            pending = self._callbacks(thread, turn, decision.callbacks, called_back)
            # The customer answered one shop's question: only that shop is phoned
            if not pending and (callback_turn or not thread.shops_left):
                break
            if decision.thinking:
                self._say(thread, turn, "thinking", decision.thinking)

        if not placed and not cached:
            self._say(
                thread, turn, "thinking", "I couldn't find any shop to call for this."
            )
            return False
        # The answer covers everything known for this request: a callback or "try
        # other shops" adds to what earlier turns heard, it doesn't replace it
        known = [
            r
            for r in thread.records.values()
            if r.summary is not None and r.turn >= thread.request_turn
        ]
        answer = await master.answer(session, brief, turn, known, cached)
        thread.emit(answer)
        thread.said.append(("master", answer.lead))
        if decision and decision.ask:
            self._say(thread, turn, "question", decision.ask)
            return True
        # A shop asked something only the customer knows: the answer's note says so,
        # and the customer's next message goes back to that shop.
        return any(r.summary and r.summary.outcome == "needs_info" for r in placed)
