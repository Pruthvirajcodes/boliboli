"""The master agent's judgement: the rules alone, then the model with the rules as its net."""

import json
from typing import Any, cast

import aiohttp
import pytest

from boliboli import master, sarvam
from boliboli.master import Context, item_key, parse_budget
from boliboli.models import (
    CachedResult,
    CallRecord,
    CallSummary,
    Chip,
    Outcome,
    Price,
    Shop,
)

SESSION = cast(aiohttp.ClientSession, object())  # chat is faked; never touched
PG = "a single room PG in HSR under 14k"


def shop(i: int, name: str | None = None) -> Shop:
    return Shop(
        id=f"s{i}",
        name=name or f"Shop {i}",
        phone=f"+9198000000{i:02}",
        area="HSR Layout",
        language="kn",
        source="maps",
    )


def record(
    i: int,
    outcome: Outcome = "answered",
    *,
    amount: int | None = None,
    round: int = 1,
    question: str | None = None,
    callback_at: str | None = None,
    name: str | None = None,
) -> CallRecord:
    return CallRecord(
        call_id=f"c{i}",
        shop=shop(i, name),
        turn=1,
        round=round,
        summary=CallSummary(
            outcome=outcome,
            headline=f"₹{amount:,} a month" if amount else outcome.replace("_", " "),
            details=["Deposit 2 months"] if amount else [],
            chip=Chip(kind="price", label=f"₹{amount:,}") if amount else None,
            price=Price(amount=amount, unit="a month") if amount else None,
            question=question,
            callback_at=callback_at,
        ),
    )


def fake_chat(monkeypatch: pytest.MonkeyPatch, reply: Any) -> list[str]:
    """Sarvam's model answers `reply` (a dict becomes JSON); returns the prompts it saw."""
    seen: list[str] = []

    async def chat(
        _session: object, system: str, user: str, max_tokens: int = 400
    ) -> str:
        seen.append(user)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)

    monkeypatch.setattr(sarvam, "chat", chat)
    return seen


# ---- reading ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "budget"),
    [
        ("PG under 14k", 14000),
        ("flat under 20k in Andheri", 20000),
        ("budget 13.5 thousand", 13500),
        ("below 14,000 rupees", 14000),
        ("course for ₹500", 500),
        ("car under 4 lakh", 400000),
        ("iPhone 13 screen repair", None),
        ("dolo 650", None),
        ("hall for 300 guests", None),
    ],
)
def test_parse_budget(text: str, budget: int | None) -> None:
    assert parse_budget(text) == budget


def test_item_key_is_the_thing_without_place_budget_or_filler() -> None:
    assert item_key("I need Dolo 650 tablets in HSR, just call") == "dolo 650 tablet"
    assert item_key("dolo 650 tablet near Indiranagar") == "dolo 650 tablet"
    assert item_key(PG) == "single room pg"


@pytest.mark.anyio
async def test_a_pg_request_asks_once_then_calls() -> None:
    first = master.rules_read(Context(), PG)
    assert first.action == "ask"
    assert first.questions == [
        "With food or without?",
        "When do you want to move in?",
        "Is it for a man or a woman?",
    ]
    brief = first.brief
    assert brief is not None
    assert (brief.area, brief.city, brief.budget) == ("HSR Layout", "Bengaluru", 14000)
    assert (brief.scenario, brief.item, brief.call) == (
        "rent-pg",
        "single room pg",
        "PG paying guest accommodation",
    )
    assert (
        brief.budget_policy == "say_upfront" and not brief.bargain
    )  # rent: it matters
    assert brief.emphasis[:2] == ["HSR", "under 14k"]

    asked = " ".join(first.questions)
    ctx = Context(said=[("customer", PG), ("master", asked)], brief=brief, waiting=True)
    second = master.rules_read(ctx, "with food, next week, for my sister")
    assert second.action == "call" and not second.questions
    assert second.brief is not None
    assert "with food, next week, for my sister" in second.brief.known[-1]


@pytest.mark.anyio
async def test_a_request_with_no_place_asks_where_first() -> None:
    first = master.rules_read(Context(), "iPhone 13 screen repair")
    assert first.action == "ask" and first.questions[0] == master.WHERE
    assert first.brief is not None and first.brief.budget is None
    ctx = Context(
        said=[
            ("customer", "iPhone 13 screen repair"),
            ("master", " ".join(first.questions)),
        ],
        brief=first.brief,
        waiting=True,
    )
    second = master.rules_read(ctx, "Koramangala, compatible is fine")
    assert second.action == "call" and second.brief is not None
    assert second.brief.area == "Koramangala"


@pytest.mark.anyio
async def test_just_call_calls_at_once_and_medicine_has_no_budget_talk() -> None:
    read = master.rules_read(Context(), "dolo 650 in Indiranagar, just call")
    assert read.action == "call" and read.brief is not None
    assert read.brief.budget_policy == "never" and not read.brief.bargain
    assert read.brief.price_kind == "fixed" and read.brief.reuse_hours == 24
    assert read.brief.item == "dolo 650"


@pytest.mark.anyio
async def test_a_budget_is_never_a_reason_to_bargain() -> None:
    read = master.rules_read(Context(), "2bhk flat in Andheri under 20k, just call")
    assert read.brief is not None
    assert read.brief.budget == 20000 and read.brief.bargain is False
    asked = master.rules_read(
        Context(), "2bhk flat in Andheri under 20k, bargain a bit, just call"
    )
    assert asked.brief is not None and asked.brief.bargain is True


@pytest.mark.anyio
async def test_follow_ups_in_the_same_thread() -> None:
    brief = master.rules_brief(PG)
    ctx = Context(
        said=[("customer", PG)], brief=brief, records=[record(1, amount=14000)]
    )
    more = master.rules_read(ctx, "not happy, try other shops")
    assert (more.action, more.more, more.fresh) == ("call", True, False)
    fresh = master.rules_read(ctx, "call again for fresh prices")
    assert (fresh.action, fresh.fresh) == ("call", True)
    new = master.rules_read(ctx, "also get me dolo 650 tablets in HSR, just call")
    assert new.brief is not None and new.brief.scenario == "med-common" and not new.more
    thanks = master.rules_read(ctx, "thanks!")
    assert thanks.action == "reply" and thanks.say
    hello = master.rules_read(Context(), "hello")
    assert hello.action == "reply" and "phone" in hello.say


@pytest.mark.anyio
async def test_an_answer_to_a_shops_question_calls_that_shop_back() -> None:
    brief = master.rules_brief(PG)
    stuck = record(2, "needs_info", question="Is food needed?")
    ctx = Context(brief=brief, records=[record(1, amount=14000), stuck], waiting=True)
    read = master.rules_read(ctx, "yes, veg food")
    assert read.action == "call" and not read.more
    assert [(c.call_id, c.tell) for c in read.callbacks] == [("c2", "yes, veg food")]


# ---- between rounds -------------------------------------------------------------------


@pytest.mark.anyio
async def test_decide_keeps_going_until_there_is_enough() -> None:
    brief = master.rules_brief(PG)
    round_one = [
        record(1, amount=14000),
        record(2, "callback_later", callback_at="after 5 pm", name="Sri Lakshmi PG"),
        record(3, "no_answer"),
    ]
    go = master.rules_decide(brief, round_one, 1, 5)
    assert not go.finish
    assert go.thinking == (
        "1 of 3 answered. Sri Lakshmi PG said to call back after 5 pm. Trying 3 more."
    )
    enough = master.rules_decide(
        brief,
        [
            *round_one,
            record(4, amount=13000, round=2),
            record(5, amount=13500, round=2),
        ],
        2,
        2,
    )
    assert enough.finish and enough.ask is None


@pytest.mark.anyio
async def test_decide_stops_at_the_caps() -> None:
    brief = master.rules_brief(PG)
    none = [record(1, "no_answer"), record(2, "busy")]
    assert (master.rules_decide(brief, none, 1, 0)).finish  # nobody left to phone
    assert (master.rules_decide(brief, none, master.MAX_ROUNDS, 9)).finish
    assert not (master.rules_decide(brief, none, 1, 9)).finish


@pytest.mark.anyio
async def test_decide_asks_the_customer_when_shops_all_ask_the_same_thing() -> None:
    brief = master.rules_brief(PG)
    round_one = [
        record(1, "needs_info", question="Boys or girls?", name="Comfort Stay"),
        record(2, "needs_info", question="For a boy or a girl?"),
        record(3, "no_answer"),
    ]
    decision = master.rules_decide(brief, round_one, 1, 6)
    assert decision.finish and decision.ask == "Comfort Stay asked: Boys or girls?"


# ---- the answer -------------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_answer_puts_the_cheapest_first_and_says_so() -> None:
    brief = master.rules_brief(PG)
    records = [
        record(1, "no_answer"),
        record(2, amount=14000),
        record(3, "needs_info", question="Is food needed?", name="Comfort Stay"),
        record(4, amount=13000, name="Green Nest PG"),
        record(5, "callback_later", callback_at="after 5 pm"),
    ]
    cached = CachedResult(
        turn=1,
        id="k1",
        shop=shop(9, "Sai Comforts"),
        summary=CallSummary(
            outcome="answered",
            headline="₹13,800",
            price=Price(amount=13800, unit="a month"),
        ),
        verified_at="2026-11-28T10:00:00Z",  # type: ignore[arg-type]
    )
    answer = master.rules_answer(brief, 1, records, [cached])
    assert [i.ref for i in answer.items] == ["c4", "k1", "c2", "c5", "c3", "c1"]
    assert (
        answer.lead
        == "3 of 6 shops answered. Lowest is ₹13,000 a month at Green Nest PG."
    )
    assert answer.recommendation is not None and answer.recommendation.ref == "c4"
    assert answer.items[0].lines == ["Deposit 2 months"] and answer.items[0].chip
    assert (
        answer.note
        == "Comfort Stay asked: Is food needed? Tell me and I'll call them back."
    )


@pytest.mark.anyio
async def test_the_answer_is_honest_when_nobody_answered() -> None:
    brief = master.rules_brief(
        "ambulance from Koramangala to Manipal, basic, just call"
    )
    answer = master.rules_answer(
        brief, 1, [record(1, "no_answer"), record(2, "busy")], []
    )
    assert answer.lead == "None of the 2 shops could answer."
    assert (
        answer.recommendation is None
        and answer.note is not None
        and "108" in answer.note
    )


@pytest.mark.anyio
async def test_a_shop_phoned_twice_is_shown_once() -> None:
    brief = master.rules_brief(PG)
    first = record(1, "needs_info", question="Food?")
    again = record(1, amount=13500).model_copy(
        update={"call_id": "c1b", "callback": True}
    )
    answer = master.rules_answer(brief, 2, [first, again], [])
    assert [i.ref for i in answer.items] == ["c1b"] and answer.note is None


# ---- with the model ---------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_model_improves_the_brief_but_cannot_invent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = fake_chat(
        monkeypatch,
        {
            "action": "call",
            "scenario": "repair-phone-screen",
            "brief": {
                "title": "iPhone 15 screen replacement",
                "item": "iPhone 15 Screens",
                "call": "mobile repair shop",
                "area": "Koramangala",
                "city": "bangalore",
                "goal": "Price of a new screen",
                "known": ["Compatible screen is fine"],
                "shop_questions": [{"q": "Which model?", "a": "iPhone 15"}, {"q": 5}],
                "budget": 15000,
                "budget_policy": "say_upfront",
                "bargain": True,
                "emphasis": ["iPhone 15", "Koramangala", "cheap"],
            },
        },
    )
    read = await master.read(
        SESSION,
        Context(known_items=["iphone 15 screen"]),
        "iPhone 15 screen repair in Koramangala, compatible is ok",
    )
    assert "[repair-phone-screen]" in seen[0] and "iphone 15 screen" in seen[0]
    brief = read.brief
    assert read.action == "call" and brief is not None
    assert (brief.title, brief.item, brief.city) == (
        "iPhone 15 screen replacement",
        "iphone 15 screen",
        "Bengaluru",
    )
    assert brief.budget is None  # the customer never said ₹15,000
    assert brief.budget_policy == "if_asked" and brief.bargain is False
    assert brief.emphasis == ["iPhone 15", "Koramangala"]  # only their own words
    assert [q.q for q in brief.shop_questions] == ["Which model?"]
    assert brief.known[-1] == "Compatible screen is fine"


@pytest.mark.anyio
async def test_the_model_may_ask_but_never_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = {
        "action": "ask",
        "questions": ["Single or sharing?", "Food?", "a", "b"],
        "brief": {},
    }
    fake_chat(monkeypatch, reply)
    first = await master.read(SESSION, Context(), "PG in HSR")
    assert first.action == "ask" and len(first.questions) == 3
    ctx = Context(
        said=[("customer", "PG in HSR"), ("master", "Single or sharing?")],
        brief=first.brief,
        waiting=True,
    )
    second = await master.read(SESSION, ctx, "single")
    assert second.action == "call" and second.brief is not None


@pytest.mark.parametrize(
    "reply",
    ["no json here", '{"action": "dance"}', "{broken", sarvam.SarvamBusy("503")],
)
@pytest.mark.anyio
async def test_a_garbled_model_falls_back_to_the_rules(
    monkeypatch: pytest.MonkeyPatch, reply: Any
) -> None:
    fake_chat(monkeypatch, reply)
    text = "dolo 650 in Indiranagar, just call"
    assert await master.read(SESSION, Context(), text) == master.rules_read(
        Context(), text
    )
    brief = master.rules_brief(PG)
    records = [record(1, amount=14000), record(2, "no_answer")]
    assert await master.decide(SESSION, brief, records, 1, 5) == master.rules_decide(
        brief, records, 1, 5
    )
    assert await master.answer(SESSION, brief, 1, records, []) == master.rules_answer(
        brief, 1, records, []
    )


@pytest.mark.anyio
async def test_the_model_decides_within_the_caps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = fake_chat(
        monkeypatch,
        {
            "finish": False,
            "thinking": "Only one price so far. Trying 3 more.",
            "ask": "Budget?",
            "callbacks": [{"call_id": "nope", "tell": "x"}],
        },
    )
    brief = master.rules_brief(PG)
    records = [record(1, amount=14000), record(2, "no_answer")]
    decision = await master.decide(SESSION, brief, records, 1, 5)
    assert not decision.finish and decision.thinking.startswith("Only one price")
    assert decision.ask is None and decision.callbacks == []  # no shop asked anything
    assert (await master.decide(SESSION, brief, records, master.MAX_ROUNDS, 5)).finish
    assert len(seen) == 1  # at a cap the model isn't even asked


@pytest.mark.anyio
async def test_the_models_answer_keeps_every_shop_and_only_real_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_chat(
        monkeypatch,
        {
            "lead": "Green Nest is the best fit at ₹13,000.",
            "recommend": {"ref": "c2", "reason": "Cheapest, and a room is free now"},
            "items": [
                {
                    "ref": "c2",
                    "headline": "₹13,000, room free now",
                    "lines": ["1 month advance"],
                },
                {"ref": "ghost", "headline": "₹9,000"},
                {"ref": "c2", "headline": "again"},
            ],
            "note": None,
        },
    )
    brief = master.rules_brief(PG)
    records = [
        record(1, amount=14000),
        record(2, amount=13000, name="Green Nest PG"),
        record(3, "busy"),
    ]
    answer = await master.answer(SESSION, brief, 1, records, [])
    assert [i.ref for i in answer.items] == ["c2", "c1", "c3"]
    assert answer.items[0].headline == "₹13,000, room free now"
    assert answer.items[0].lines == ["1 month advance"]
    assert answer.items[0].phone == records[1].shop.phone and answer.items[0].chip
    assert answer.lead.startswith("Green Nest") and answer.recommendation is not None
    assert (answer.recommendation.shop_name, answer.recommendation.reason) == (
        "Green Nest PG",
        "Cheapest, and a room is free now",
    )


# ---- callbacks ----------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_callback_carries_the_customers_words_never_the_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = record(2, "needs_info", question="For a boy or a girl?")
    fake_chat(
        monkeypatch,
        {
            "action": "call",
            "callbacks": [
                {"call_id": "c2", "tell": "The customer is a 24-year-old woman."},
                {"call_id": "c2", "tell": "the same shop twice"},
                {"call_id": "c1", "tell": "a shop that answered"},
                {"call_id": "c3", "tell": "a shop that refused"},
                {"call_id": "c9", "tell": "a call that never happened"},
            ],
        },
    )
    ctx = Context(
        said=[("customer", PG), ("master", "Shop 2 asked: For a boy or a girl?")],
        brief=master.rules_brief(PG),
        records=[record(1, amount=14000), asked, record(3, "refused")],
        waiting=True,
    )
    read = await master.read(SESSION, ctx, "for my sister")
    assert read.callbacks == [master.CallbackPlan(call_id="c2", tell="for my sister")]


def test_a_shop_already_called_back_has_no_open_question() -> None:
    first = record(2, "needs_info", question="Food?")
    again = record(2, amount=13000).model_copy(update={"call_id": "c7"})
    assert list(master.open_questions([record(1, "wrong_number"), first])) == ["c2"]
    assert master.open_questions([first, again]) == {}


@pytest.mark.anyio
async def test_mid_turn_a_shop_is_told_only_what_the_customer_already_said(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = {
        "finish": False,
        "thinking": "Calling Shop 2 back.",
        "callbacks": [
            {"call_id": "c2", "tell": "They want vegetarian food, budget 9k."}
        ],
    }
    fake_chat(monkeypatch, reply)
    records = [record(1, amount=14000), record(2, "needs_info", question="Veg food?")]
    brief = master.rules_brief(PG)
    # Nothing known from the customer: the model's answer would be invented
    assert (await master.decide(SESSION, brief, records, 1, 5)).callbacks == []

    said = 'Asked "With food or without?", the customer said: "veg food only"'
    knows = brief.model_copy(update={"known": [said, "Moving in next week"]})
    decision = await master.decide(SESSION, knows, records, 1, 5)
    assert decision.callbacks == [master.CallbackPlan(call_id="c2", tell=said)]


def test_a_test_number_never_reaches_the_answer() -> None:
    private = record(1, amount=14000)
    private.shop = private.shop.model_copy(update={"source": "test"})
    answer = master.rules_answer(
        master.rules_brief(PG), 1, [private, record(2, amount=13000)], []
    )
    assert {i.shop_name: i.phone for i in answer.items} == {
        "Shop 1": "",
        "Shop 2": "+919800000002",
    }


@pytest.mark.anyio
async def test_the_model_says_whether_a_follow_up_means_other_shops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = Context(
        said=[("customer", PG)],
        brief=master.rules_brief(PG),
        records=[record(1, amount=14000)],
    )
    follow_up = "and does that include the wifi?"
    assert master.rules_read(ctx, follow_up).more  # the rules' catch-all guess

    fake_chat(monkeypatch, {"action": "call", "more": False})
    assert not (
        await master.read(SESSION, ctx, follow_up)
    ).more  # the model is believed
    fake_chat(monkeypatch, {"action": "call", "more": True})
    assert (await master.read(SESSION, ctx, follow_up)).more
    fake_chat(monkeypatch, {"action": "call"})  # it didn't say: the rules' guess stands
    assert (await master.read(SESSION, ctx, follow_up)).more
    fake_chat(monkeypatch, {"action": "call", "more": "yes"})  # not a yes or no
    assert (await master.read(SESSION, ctx, follow_up)).more


@pytest.mark.anyio
async def test_the_customer_is_asked_once_per_request_across_turns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asks = {"action": "ask", "questions": ["Veg or non-veg food?"]}
    fake_chat(monkeypatch, asks)
    brief = master.rules_brief(PG)
    later = Context(  # two turns on: the questions were asked and answered long ago
        said=[("customer", PG), ("master", "With food?"), ("customer", "yes")],
        brief=brief,
        records=[record(1, amount=14000)],
        asked=True,
    )
    read = await master.read(SESSION, later, "what about the deposit?")
    assert read.action == "call" and read.questions == []

    # Never asked yet in this thread: the model may ask
    fresh = later.model_copy(update={"asked": False})
    assert (
        await master.read(SESSION, fresh, "what about the deposit?")
    ).action == "ask"

    # A different need is a new request, and gets its own questions
    other = {**asks, "brief": {"item": "dolo 650 tablet", "title": "Dolo 650"}}
    fake_chat(monkeypatch, other)
    read = await master.read(SESSION, later, "also need dolo 650 tablets")
    assert read.action == "ask" and read.brief is not None
    assert read.brief.item == "dolo 650 tablet"
