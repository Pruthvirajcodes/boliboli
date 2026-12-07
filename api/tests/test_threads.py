"""The runner's mechanics, with the master agent, the shops and the phone all stubbed."""

import asyncio
import time
from datetime import timedelta
from typing import Any

import pytest

from boliboli import master, threads
from boliboli.models import (
    Answer,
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
    TurnDone,
)
from boliboli.settings import settings
from boliboli.store import Store
from boliboli.threads import Busy, Found, Runner, Thread


def brief(item: str = "dolo 650") -> Brief:
    return Brief(
        title=item,
        item=item,
        call="pharmacy",
        area="HSR Layout",
        city="Bengaluru",
        goal="x",
    )


def shop(i: int, source: str = "maps") -> Shop:
    return Shop.model_validate(
        {
            "id": f"s{i}",
            "name": f"Shop {i}",
            "phone": f"+9198000000{i:02}",
            "area": "HSR Layout",
            "language": "kn",
            "source": source,
        }
    )


class Shops:
    def __init__(self, n: int = 20, source: str = "maps") -> None:
        self.shops = [shop(i, source) for i in range(n)]
        self.asked = 0

    async def find(self, brief: Brief, real: bool | None = None) -> Found:
        self.asked += 1
        return Found(list(self.shops), f"Found {len(self.shops)} shops.")


class Phone:
    """Answers every call; `outcomes` overrides by shop id, `boom` raises, `hold`
    keeps every line open until it is set (or the call is cancelled and hung up)."""

    def __init__(self, outcomes: dict[str, CallSummary] | None = None) -> None:
        self.outcomes = outcomes or {}
        self.calls: list[CallRecord] = []
        self.boom = False
        self.hold: asyncio.Event | None = None
        self.hung_up: list[str] = []

    async def call(
        self, thread: Thread, brief: Brief, record: CallRecord
    ) -> CallSummary:
        self.calls.append(record)
        if self.boom:
            raise RuntimeError("line exploded")
        if self.hold:
            try:
                await self.hold.wait()
            except asyncio.CancelledError:
                self.hung_up.append(record.shop.id)  # as the real dialer does
                raise
        return self.outcomes.get(
            record.shop.id, CallSummary(outcome="answered", headline="₹30 a strip")
        )


class Master:
    """A scripted master agent: one Read per customer message, a Decision per round."""

    def __init__(self, reads: list[master.Read], finish_after: int = 1) -> None:
        self.reads, self.finish_after = reads, finish_after
        self.contexts: list[master.Context] = []
        self.ask: str | None = None
        # Callbacks the master keeps asking for after every round
        self.callbacks: list[dict[str, str]] = []

    async def read(self, _s: Any, ctx: master.Context, _t: str) -> master.Read:
        self.contexts.append(ctx)
        return self.reads.pop(0)

    async def decide(
        self, _s: Any, _b: Brief, records: list[CallRecord], round_no: int, left: int
    ) -> master.Decision:
        done = round_no >= self.finish_after
        return master.Decision.model_validate(
            {
                "finish": done,
                "thinking": f"Round {round_no} done. Trying more.",
                "ask": self.ask,
                "callbacks": self.callbacks,
            }
        )

    async def answer(
        self,
        _s: Any,
        _b: Brief,
        turn: int,
        records: list[CallRecord],
        cached: list[CachedResult],
    ) -> Answer:
        return Answer(turn=turn, lead=f"{len(records)} called, {len(cached)} reused.")


@pytest.fixture
def phone() -> Phone:
    return Phone()


@pytest.fixture
def shops() -> Shops:
    return Shops()


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch, shops: Shops, phone: Phone) -> Runner:
    monkeypatch.setattr(settings, "calls_per_round", 3)
    monkeypatch.setattr(settings, "ask_cooldown_hours", 24.0)
    return Runner(Store(ask_cooldown=timedelta(hours=24)), shops, phone)


def use(monkeypatch: pytest.MonkeyPatch, m: Master) -> Master:
    for name in ("read", "decide", "answer"):
        monkeypatch.setattr(threads.master, name, getattr(m, name))
    return m


def call(**extra: Any) -> master.Read:
    return master.Read.model_validate({"action": "call", **extra})


def of[E](thread: Thread, kind: type[E], turn: int | None = None) -> list[E]:
    return [
        e
        for e in thread.events
        if isinstance(e, kind) and (turn is None or getattr(e, "turn", turn) == turn)
    ]


@pytest.mark.anyio
async def test_a_question_ends_the_turn_waiting_then_the_answer_starts_calls(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = use(
        monkeypatch,
        Master(
            [
                master.Read(action="ask", questions=["Which strength?"]),
                call(brief=brief()),
            ]
        ),
    )
    thread = Thread()
    await runner.run_turn(thread, "dolo")
    assert [e.kind for e in of(thread, MasterSaid)] == ["question"]
    assert thread.events[-1] == TurnDone(turn=1, waiting=True) and thread.waiting
    assert of(thread, CallStarted) == [] and not thread.busy

    await runner.run_turn(thread, "650, one strip")
    assert m.contexts[1].waiting and m.contexts[1].said[0] == ("customer", "dolo")
    assert len(of(thread, CallStarted)) == 3
    assert [type(e) for e in thread.events[-2:]] == [Answer, TurnDone]
    assert thread.events[-1] == TurnDone(turn=2, waiting=False)
    assert len([e for e in thread.events if isinstance(e, TurnDone)]) == 2


@pytest.mark.anyio
async def test_rounds_with_a_thinking_note_between_and_a_summary_per_call(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())], finish_after=2))
    thread = Thread()
    await runner.run_turn(thread, "dolo 650 in HSR")
    assert [(r.round, r.calls) for r in of(thread, RoundStarted)] == [(1, 3), (2, 3)]
    assert [e.round for e in of(thread, CallStarted)] == [1, 1, 1, 2, 2, 2]
    notes = [e.text for e in of(thread, MasterSaid)]
    assert notes == ["Found 20 shops.", "Round 1 done. Trying more."]
    assert len(of(thread, CallSummarised)) == 6 and len(thread.shops_left) == 14
    kinds = [type(e) for e in thread.events]
    assert kinds.index(RoundStarted) < kinds.index(CallStarted) < kinds.index(Answer)


@pytest.mark.anyio
async def test_a_turn_stops_at_four_rounds_and_twelve_calls(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())], finish_after=99))
    thread = Thread()
    await runner.run_turn(thread, "dolo 650 in HSR")
    assert len(of(thread, RoundStarted)) == master.MAX_ROUNDS == 4
    assert len(of(thread, CallStarted)) == 12 == threads.MAX_CALLS

    monkeypatch.setattr(settings, "calls_per_round", 5)
    use(monkeypatch, Master([call(brief=brief("crocin"))], finish_after=99))
    wide = Thread()
    await runner.run_turn(wide, "crocin in HSR")
    assert len(of(wide, CallStarted)) == 12  # 5 + 5 + 2


@pytest.mark.anyio
async def test_a_call_or_a_master_that_fails_still_ends_the_turn(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())]))
    phone.boom = True
    thread = Thread()
    await runner.run_turn(thread, "dolo 650 in HSR")
    assert {e.summary.outcome for e in of(thread, CallSummarised)} == {"failed"}
    assert isinstance(thread.events[-1], TurnDone) and not thread.busy

    use(monkeypatch, Master([]))  # read() raises: nothing left to pop
    await runner.run_turn(thread, "again")
    assert of(thread, MasterSaid, 2)[-1].text.startswith("Something went wrong")
    assert thread.events[-1] == TurnDone(turn=2, waiting=False)


@pytest.mark.anyio
async def test_a_shops_question_goes_to_the_customer_and_the_answer_goes_back(
    runner: Runner, shops: Shops, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = CallSummary(
        outcome="needs_info", headline="Asked about food", question="With food?"
    )
    phone.outcomes = {"s1": asks}
    m = use(monkeypatch, Master([call(brief=brief())]))
    m.ask = "Shop 1 asked: with food?"
    thread = Thread()
    await runner.run_turn(thread, "pg in HSR")
    assert of(thread, MasterSaid)[-1].kind == "question"
    assert thread.events[-1] == TurnDone(turn=1, waiting=True)
    first = next(r for r in thread.records.values() if r.shop.id == "s1")

    m.ask = None
    m.reads.append(
        call(callbacks=[{"call_id": first.call_id, "tell": "Yes, with food."}])
    )
    await runner.run_turn(thread, "yes with food")
    again = of(thread, CallStarted, 2)
    assert [(e.shop.id, e.callback) for e in again] == [("s1", True)]
    record = thread.records[again[0].call_id]
    assert (record.asked, record.tell) == ("With food?", "Yes, with food.")
    assert shops.asked == 1  # no new lookup
    assert m.contexts[1].records and m.contexts[1].waiting


@pytest.mark.anyio
async def test_only_a_shop_that_asked_is_called_back_and_only_once_a_turn(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    phone.outcomes = {
        "s1": CallSummary(outcome="needs_info", headline="Asked", question="Food?"),
        "s2": CallSummary(outcome="refused", headline="Didn't want to talk"),
    }
    m = use(monkeypatch, Master([call(brief=brief())]))
    thread = Thread()
    await runner.run_turn(thread, "pg in HSR")
    ids = {r.shop.id: r.call_id for r in thread.records.values()}

    wanted = [
        {"call_id": ids["s1"], "tell": "yes, with food"},
        {"call_id": ids["s1"], "tell": "the same call again"},
        {"call_id": ids["s2"], "tell": "a shop that refused"},
        {"call_id": ids["s0"], "tell": "a shop that already answered"},
        {"call_id": "ghost", "tell": "a call that never happened"},
    ]
    m.reads.append(call(callbacks=wanted))
    m.finish_after = 99
    m.callbacks = wanted  # and it asks again after every round
    phone.outcomes = {}  # this time the shop answers
    await runner.run_turn(thread, "yes with food")
    again = of(thread, CallStarted, 2)
    assert [(e.shop.id, e.callback) for e in again] == [("s1", True)]
    assert len(of(thread, RoundStarted, 2)) == 1  # no new shops on a callback turn

    # Its question is answered now, so it can't be called back a second time
    m.reads.append(call(callbacks=wanted))
    await runner.run_turn(thread, "tell them again")
    assert [e.shop.id for e in of(thread, CallStarted, 3) if e.callback] == []


@pytest.mark.anyio
async def test_earlier_answers_are_reused_until_fresh_calls_are_asked_for(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())]))
    await runner.run_turn(Thread(), "dolo 650 in HSR")

    use(monkeypatch, Master([call(brief=brief()), call(brief=brief(), fresh=True)]))
    second = Thread()
    await runner.run_turn(second, "dolo 650 in HSR")
    assert len(of(second, CachedResult)) == 3 and of(second, CallStarted) == []
    answer = of(second, Answer)[0]
    assert answer.lead == "0 called, 3 reused." and "call again" in (answer.note or "")

    await runner.run_turn(second, "call again")
    assert of(second, CachedResult, 2) == [] and len(of(second, CallStarted, 2)) == 3


@pytest.mark.anyio
async def test_a_different_request_never_gets_another_requests_answers(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old bug: two requests in the same area shared one search."""
    use(monkeypatch, Master([call(brief=brief("single room pg"))]))
    await runner.run_turn(Thread(), "pg in HSR")
    use(monkeypatch, Master([call(brief=brief("dolo 650"))]))
    other = Thread()
    await runner.run_turn(other, "dolo 650 in HSR")
    assert of(other, CachedResult) == [] and len(of(other, CallStarted)) == 3


@pytest.mark.anyio
async def test_try_other_shops_calls_new_ones_and_says_so_when_none_are_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "calls_per_round", 3)
    runner = Runner(Store(), Shops(5), Phone())
    use(
        monkeypatch,
        Master([call(brief=brief()), call(more=True), call(more=True)]),
    )
    thread = Thread()
    await runner.run_turn(thread, "dolo 650 in HSR")
    await runner.run_turn(thread, "not happy, try other shops")
    assert [e.shop.id for e in of(thread, CallStarted)] == [
        "s0",
        "s1",
        "s2",
        "s3",
        "s4",
    ]
    await runner.run_turn(thread, "more")
    assert of(thread, CallStarted, 3) == []
    assert "every shop" in of(thread, MasterSaid, 3)[-1].text

    # Test numbers stand in for the next shops, so they can be phoned again
    tests = Runner(Store(), Shops(2, "test"), Phone())
    use(monkeypatch, Master([call(brief=brief()), call(more=True)]))
    t = Thread()
    await tests.run_turn(t, "dolo 650 in HSR")
    await tests.run_turn(t, "try other shops")
    assert [e.shop.id for e in of(t, CallStarted)] == ["s0", "s1", "s0", "s1"]


@pytest.mark.anyio
async def test_a_second_message_is_refused_while_a_turn_runs(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())]))
    thread = runner.start("dolo 650 in HSR")
    assert thread.busy and runner.threads[thread.id] is thread
    with pytest.raises(Busy):
        runner.post(thread, "hello?")
    queue = thread.subscribe()
    async with asyncio.timeout(2):
        while not isinstance(await queue.get(), TurnDone):
            pass
    assert not thread.busy


@pytest.mark.anyio
async def test_a_test_number_is_dialled_but_never_sent_to_the_app(
    monkeypatch: pytest.MonkeyPatch, phone: Phone
) -> None:
    monkeypatch.setattr(settings, "calls_per_round", 3)
    use(monkeypatch, Master([call(brief=brief()), call(brief=brief())]))
    runner = Runner(Store(), Shops(2, source="test"), phone)
    thread = Thread()
    await runner.run_turn(thread, "dolo 650 in HSR")
    assert [r.shop.phone for r in phone.calls] == ["+919800000000", "+919800000001"]
    assert [e.shop.phone for e in of(thread, CallStarted)] == ["", ""]
    assert "+9198000000" not in "".join(e.model_dump_json() for e in thread.events)
    # A shop from the map keeps its number: it is public, and the Call button needs it
    listed = Thread()
    await Runner(Store(), Shops(1), phone).run_turn(listed, "dolo 650 in HSR")
    assert of(listed, CallStarted)[0].shop.phone == "+919800000000"


async def until(done: Any) -> None:
    for _ in range(200):
        if done():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("never happened")


@pytest.mark.anyio
async def test_stop_hangs_up_the_calls_and_ends_the_turn(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief()), call(brief=brief(), more=True)]))
    phone.hold = asyncio.Event()
    thread = runner.start("dolo 650 in HSR")
    await until(lambda: len(phone.calls) == 3)
    assert runner.stop(thread) and thread.task is not None
    await thread.task

    assert sorted(phone.hung_up) == ["s0", "s1", "s2"]
    assert thread.events[-1] == TurnDone(turn=1, waiting=False) and not thread.busy
    assert of(thread, MasterSaid)[-1].text == threads.STOPPED
    assert of(thread, Answer) == []
    # No card is left ringing: each call ended and has a summary
    assert [e.outcome for e in of(thread, CallEnded)] == ["failed"] * 3
    assert [e.summary.headline for e in of(thread, CallSummarised)] == ["Stopped"] * 3
    assert not runner.stop(thread)  # nothing is running now

    # The chat carries on afterwards
    phone.hold = None
    runner.post(thread, "try other shops")
    assert thread.task is not None
    await thread.task
    assert len(of(thread, CallStarted, 2)) == 3 and of(thread, Answer, 2)


@pytest.mark.anyio
async def test_stop_while_the_master_is_still_reading(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()

    async def slow_read(*_: Any) -> master.Read:
        await gate.wait()
        return call(brief=brief())

    monkeypatch.setattr(threads.master, "read", slow_read)
    thread = runner.start("dolo 650 in HSR")
    await asyncio.sleep(0.01)
    assert runner.stop(thread) and thread.task is not None
    await thread.task
    assert phone.calls == [] and thread.events[-1] == TurnDone(turn=1, waiting=False)


@pytest.mark.anyio
async def test_a_turn_nobody_watches_is_stopped_after_a_minute(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())]))
    phone.hold = asyncio.Event()
    thread = runner.start("dolo 650 in HSR")
    await until(lambda: len(phone.calls) == 3)
    started = thread.unwatched_since
    assert started is not None  # nobody opened the page yet

    queue = thread.subscribe()  # the customer is watching
    runner.sweep(started + 10_000)
    assert thread.busy and phone.hung_up == []

    thread.unsubscribe(queue)  # they close the page
    left = thread.unwatched_since
    assert left is not None
    runner.sweep(left + threads.ABANDONED_AFTER - 1)
    assert phone.hung_up == []  # a reload or a flaky network gets a minute
    runner.sweep(left + threads.ABANDONED_AFTER + 1)
    assert thread.task is not None
    await thread.task
    assert sorted(phone.hung_up) == ["s0", "s1", "s2"] and not thread.busy
    assert of(thread, MasterSaid)[-1].text == threads.STOPPED


@pytest.mark.anyio
async def test_a_finished_thread_is_left_alone_by_the_sweep(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief())]))
    thread = runner.start("dolo 650 in HSR")
    assert thread.task is not None
    await thread.task
    runner.sweep(time.monotonic() + 10_000)
    assert of(thread, Answer) and of(thread, MasterSaid)[-1].text != threads.STOPPED


@pytest.mark.anyio
async def test_shutdown_stops_every_turn_and_waits_for_the_hang_ups(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief()), call(brief=brief("crocin"))]))
    phone.hold = asyncio.Event()
    one, two = runner.start("dolo 650 in HSR"), runner.start("crocin in HSR")
    await until(lambda: len(phone.calls) == 6)
    await runner.shutdown()
    assert len(phone.hung_up) == 6 and not one.busy and not two.busy
    await runner.shutdown()  # nothing left: a no-op


@pytest.mark.anyio
async def test_only_so_many_turns_run_at_once(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "max_running_turns", 2)
    use(monkeypatch, Master([call(brief=brief(f"item {i}")) for i in range(4)]))
    phone.hold = asyncio.Event()
    one, two = runner.start("dolo"), runner.start("crocin")
    with pytest.raises(threads.Full):
        runner.start("a third request")
    assert list(runner.threads) == [one.id, two.id]  # no thread was made for it

    phone.hold.set()  # the calls finish
    assert one.task is not None and two.task is not None
    await asyncio.gather(one.task, two.task)
    three = runner.start("a third request")
    assert three.task is not None
    await three.task
    # A follow-up in an old thread counts too
    phone.hold = asyncio.Event()
    runner.start("x"), runner.post(one, "try other shops")
    with pytest.raises(threads.Full):
        runner.post(two, "try other shops")
    assert not two.busy
    await runner.shutdown()


@pytest.mark.anyio
async def test_other_shops_leaves_alone_a_shop_someone_just_asked(
    runner: Runner, shops: Shops, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    shops.shops = shops.shops[:3]
    use(monkeypatch, Master([call(brief=brief()), call(more=True)]))
    thread = Thread()
    await runner.run_turn(thread, "dolo 650 in HSR")
    assert thread.shops_left == []

    # Two more shops turn up; another customer's call reached one of them an hour ago
    shops.shops += [shop(3), shop(4)]
    asked = CallRecord(call_id="other-0", shop=shop(4), turn=1, round=1)
    asked.summary = CallSummary(outcome="refused", headline="Didn't want to talk")
    runner.store.save_result(brief(), asked)
    await runner.run_turn(thread, "try other shops")
    assert [e.shop.id for e in of(thread, CallStarted, 2)] == ["s3"]


@pytest.mark.anyio
async def test_the_answer_covers_everything_known_for_the_request(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def answer(_s: Any, b: Brief, turn: int, records: Any, cached: Any) -> Answer:
        return master.rules_answer(b, turn, records, cached)

    phone.outcomes = {
        "s1": CallSummary(outcome="needs_info", headline="Asked", question="Food?")
    }
    m = use(monkeypatch, Master([call(brief=brief())]))
    monkeypatch.setattr(threads.master, "answer", answer)
    thread = Thread()
    await runner.run_turn(thread, "pg in HSR")
    first = next(r for r in thread.records.values() if r.shop.id == "s1")

    # The customer answers the shop's question: one shop is called back
    phone.outcomes = {"s1": CallSummary(outcome="answered", headline="₹13,000")}
    m.reads.append(call(callbacks=[{"call_id": first.call_id, "tell": "with food"}]))
    await runner.run_turn(thread, "with food")
    after = of(thread, Answer, 2)[0]
    assert len(of(thread, CallStarted, 2)) == 1
    assert sorted(i.shop_name for i in after.items) == ["Shop 0", "Shop 1", "Shop 2"]
    shop_1 = next(i for i in after.items if i.shop_name == "Shop 1")
    assert shop_1.headline == "₹13,000"  # its latest call, not the question
    assert after.lead.startswith("3 of 3")

    # "Try other shops" adds to the same answer
    m.reads.append(call(more=True))
    await runner.run_turn(thread, "try other shops")
    assert len(of(thread, Answer, 3)[0].items) == 6

    # A different need starts a fresh answer
    m.reads.append(call(brief=brief("crocin syrup")))
    await runner.run_turn(thread, "also crocin syrup")
    assert len(of(thread, Answer, 4)[0].items) == 3 and thread.request_turn == 4


@pytest.mark.anyio
async def test_the_thread_remembers_it_has_asked_until_the_need_changes(
    runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    ask = master.Read(action="ask", questions=["Which strength?"], brief=brief())
    m = use(
        monkeypatch,
        Master(
            [
                ask,
                call(brief=brief()),
                call(more=True),
                master.Read(action="ask", questions=["How much?"], brief=brief("rice")),
            ]
        ),
    )
    thread = Thread()
    await runner.run_turn(thread, "dolo")
    await runner.run_turn(thread, "650")
    await runner.run_turn(thread, "try other shops")
    assert [c.asked for c in m.contexts] == [False, True, True]
    assert thread.asked

    await runner.run_turn(thread, "also 25 kg rice")  # a different need, asked afresh
    assert m.contexts[3].asked and thread.asked and thread.request_turn == 4
    assert of(thread, MasterSaid)[-1].questions == ["How much?"]


@pytest.mark.anyio
async def test_a_chat_idle_for_hours_is_forgotten_but_never_a_live_one(
    runner: Runner, phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, Master([call(brief=brief(f"item {i}")) for i in range(3)]))
    old, watched = runner.start("dolo"), runner.start("crocin")
    assert old.task is not None and watched.task is not None
    await asyncio.gather(old.task, watched.task)
    queue = watched.subscribe()  # someone still has this one open
    phone.hold = asyncio.Event()
    running = runner.start("zincovit")
    await until(lambda: len(phone.calls) == 9)

    later = time.monotonic() + threads.IDLE_FOR + 60
    runner.sweep(later - 3600)
    assert set(runner.threads) == {old.id, watched.id, running.id}  # not yet
    running.subscribe()  # so the sweep doesn't stop it as abandoned
    runner.sweep(later)
    assert set(runner.threads) == {watched.id, running.id}

    watched.unsubscribe(queue)
    runner.sweep(later)
    assert set(runner.threads) == {running.id}
    await runner.shutdown()


def test_a_viewer_that_stops_reading_is_dropped_not_held_in_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(threads, "SUBSCRIBER_BACKLOG", 3)
    thread = Thread()
    thread.emit(TurnDone(turn=1))
    slow, reading = thread.subscribe(), thread.subscribe()
    assert slow.maxsize == 4  # the replay, plus the backlog allowed
    for turn in range(2, 9):
        thread.emit(TurnDone(turn=turn))
        while not reading.empty():
            reading.get_nowait()  # this viewer keeps up
    assert slow.qsize() == 1 and slow.get_nowait() is None  # told to go
    assert thread.watched and reading in thread._subscribers
    thread.emit(TurnDone(turn=9))
    assert slow.empty()  # and nothing more is kept for it
    assert reading.get_nowait() == TurnDone(turn=9)
