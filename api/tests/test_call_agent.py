"""The call agent's instructions, its hang-up outcomes, and the AI summary of a call."""

import re
from typing import cast

import aiohttp
import pytest

from boliboli import sarvam
from boliboli.models import QA, Brief, CallRecord, Shop, TranscriptLine
from boliboli.pipeline import CHECK_BACK, END_CALL, GOODBYE, farewell
from boliboli.sarvam import AGENT_OUTCOMES, call_prompt, parse_summary

SHOP = Shop(
    id="s1", name="Sri Lakshmi PG", phone="+91", area="HSR Layout", language="kn"
)
BRIEF = Brief(
    title="Single room PG in HSR Layout",
    item="single room pg",
    call="PG",
    area="HSR Layout",
    city="Bengaluru",
    goal="the monthly rent for a single room and whether one is free",
    known=["For a working woman", "Moving in on the 1st"],
    shop_questions=[QA(q="Boys or girls?", a="A woman")],
    budget=20000,
    complete_when="rent per month, deposit, what is included",
)
NO_NETWORK = cast(aiohttp.ClientSession, None)


def record(**values: object) -> CallRecord:
    return CallRecord(call_id="t-1", shop=SHOP, turn=1, round=1).model_copy(
        update=values
    )


def test_the_agent_is_a_connector_and_never_bargains_by_default() -> None:
    prompt = call_prompt(BRIEF, SHOP, record())
    assert "polite connector, not a haggler" in prompt
    assert "Bargaining: OFF" in prompt and "any discount possible" not in prompt
    assert "Never name a price of your own" in prompt
    assert "never an offer" in prompt or "counter-offer" in prompt
    assert "For a working woman" in prompt and '"Boys or girls?" -> A woman' in prompt
    assert "start in Kannada" in prompt and "rent per month, deposit" in prompt


def test_the_only_rupee_figure_in_the_prompt_is_the_customers_own_budget() -> None:
    """The founder's complaint: the customer said ₹20k and the agent asked for ₹10k."""
    for policy in ("if_asked", "say_upfront"):
        prompt = call_prompt(
            BRIEF.model_copy(update={"budget_policy": policy, "bargain": True}),
            SHOP,
            record(),
        )
        assert set(re.findall(r"₹[\d,]+", prompt)) == {"₹20,000"}
    assert "ONLY if the shop asks" in call_prompt(BRIEF, SHOP, record())


def test_a_budget_that_doesnt_matter_is_never_mentioned() -> None:
    prompt = call_prompt(
        BRIEF.model_copy(update={"budget_policy": "never"}), SHOP, record()
    )
    assert "₹" not in prompt and "never mention any budget" in prompt
    none = call_prompt(BRIEF.model_copy(update={"budget": None}), SHOP, record())
    assert "₹" not in none and "hasn't said one" in none


def test_bargaining_is_one_soft_ask_without_a_number() -> None:
    prompt = call_prompt(BRIEF.model_copy(update={"bargain": True}), SHOP, record())
    assert "exactly ONE soft ask" in prompt and "any discount possible" in prompt
    assert "Never name a number of your own" in prompt and "do not ask again" in prompt


def test_an_unknown_question_ends_the_call_to_check_with_the_customer() -> None:
    prompt = call_prompt(BRIEF, SHOP, record())
    assert "call back in about 2 minutes" in prompt and '"needs_info"' in prompt
    for outcome in AGENT_OUTCOMES:
        assert f'"{outcome}"' in prompt
    assert "repeat it back once" in prompt


def test_a_callback_carries_the_question_and_the_answer() -> None:
    prompt = call_prompt(
        BRIEF, SHOP, record(callback=True, asked="Is food needed?", tell="Yes, veg")
    )
    assert (
        "CALL BACK" in prompt and "Is food needed?" in prompt and "Yes, veg" in prompt
    )
    assert "CALL BACK" not in call_prompt(BRIEF, SHOP, record())


def test_a_fixed_price_is_never_discussed() -> None:
    prompt = call_prompt(
        BRIEF.model_copy(update={"price_kind": "fixed"}), SHOP, record()
    )
    assert "never discuss it" in prompt
    ranged = call_prompt(
        BRIEF.model_copy(update={"price_kind": "inspection"}), SHOP, record()
    )
    assert "a range is a complete answer" in ranged


def test_end_call_takes_an_outcome() -> None:
    assert END_CALL.required == ["outcome"]
    assert END_CALL.properties["outcome"]["enum"] == list(AGENT_OUTCOMES)
    assert {"needs_info", "callback_later", "not_owner", "voicemail", "ivr"} <= set(
        AGENT_OUTCOMES
    )
    assert "note" in END_CALL.properties


def test_the_goodbye_promises_a_call_back_when_the_shop_is_owed_an_answer() -> None:
    assert set(CHECK_BACK) == set(GOODBYE) == set(sarvam.LANGUAGE_NAME)
    assert farewell("needs_info", "hi") == CHECK_BACK["hi"]
    assert "two minutes" in farewell("needs_info", "ta")[1]
    assert farewell("answered", "kn") == GOODBYE["kn"]
    assert farewell(None, "en") == GOODBYE["en"]


# ---- the summary ---------------------------------------------------------------------


def test_a_good_summary_is_kept_whole() -> None:
    reply = """Here you go: {"outcome": "answered", "headline": "₹13,500 a month, one room free",
      "details": ["Deposit 2 months", "Electricity extra", ""], "chip": {"kind": "price", "label": "₹13,500 / month"},
      "price": {"amount": "13,500", "unit": "per month"}, "question": null, "callback_at": null}"""
    s = parse_summary(reply, None, None, heard_anything=True)
    assert (s.outcome, s.headline) == ("answered", "₹13,500 a month, one room free")
    assert s.details == ["Deposit 2 months", "Electricity extra"]
    assert s.chip is not None and (s.chip.kind, s.chip.label) == (
        "price",
        "₹13,500 / month",
    )
    assert s.price is not None and (s.price.amount, s.price.unit) == (
        13500,
        "per month",
    )


def test_bad_pieces_are_dropped_one_by_one() -> None:
    reply = """{"outcome": "sold", "headline": "", "details": "none", "chip": {"kind": "emoji", "label": "x"},
      "price": {"amount": "about twelve"}}"""
    s = parse_summary(reply, "not_available", None, heard_anything=True)
    assert s.outcome == "not_available" and s.headline == "Not available here"
    assert s.details == [] and s.chip is None and s.price is None


@pytest.mark.parametrize("reply", ["", "no json", "{broken", "[1, 2]"])
def test_a_garbled_summary_falls_back_to_what_was_reported(reply: str) -> None:
    assert parse_summary(reply, None, None, heard_anything=False).outcome == "no_answer"
    heard = parse_summary(reply, None, None, heard_anything=True)
    assert heard.outcome == "answered" and heard.headline
    later = parse_summary(reply, "callback_later", "after 5 pm", heard_anything=True)
    assert (later.headline, later.callback_at) == ("Call back after 5 pm", "after 5 pm")
    asked = parse_summary(reply, "needs_info", "Is food needed?", heard_anything=True)
    assert asked.question == "Is food needed?" and "Is food needed?" in asked.headline
    assert parse_summary(reply, "not_owner", None, True).headline == "Owner not in"


def test_the_models_question_and_time_win_over_the_note() -> None:
    s = parse_summary(
        '{"outcome": "needs_info", "headline": "Asked if food is needed", "question": "With food or without?"}',
        "needs_info",
        "food?",
        True,
    )
    assert s.question == "With food or without?"
    s = parse_summary(
        '{"outcome": "callback_later", "callback_at": "Monday"}', None, None, True
    )
    assert s.callback_at == "Monday" and s.headline == "Asked us to call back later"


def test_details_are_capped() -> None:
    reply = '{"outcome": "answered", "headline": "ok", "details": ["a","b","c","d","e","f","g","h"]}'
    assert len(parse_summary(reply, None, None, True).details) == 6


LINES = [
    TranscriptLine(speaker="agent", said="ನಮಸ್ಕಾರ", said_en="Hello"),
    TranscriptLine(speaker="vendor", said="ಹದಿನಾಲ್ಕು ಸಾವಿರ", said_en="Fourteen thousand"),
]


@pytest.mark.anyio
async def test_summarise_reads_the_whole_transcript(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []

    async def chat(
        _session: object, _system: str, user: str, max_tokens: int = 0
    ) -> str:
        seen.append(user)
        return '{"outcome": "answered", "headline": "₹14,000 a month", "price": {"amount": 14000, "unit": "per month"}}'

    monkeypatch.setattr(sarvam, "chat", chat)
    s = await sarvam.summarise(NO_NETWORK, BRIEF, SHOP, LINES, hint="answered")
    assert s.price is not None and s.price.amount == 14000
    assert "ಹದಿನಾಲ್ಕು ಸಾವಿರ (Fourteen thousand)" in seen[0] and "Agent: " in seen[0]
    assert "the agent reported: answered" in seen[0]


@pytest.mark.anyio
async def test_summarise_never_raises_when_sarvam_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(*_: object, **__: object) -> str:
        raise sarvam.SarvamBusy("503")

    monkeypatch.setattr(sarvam, "chat", down)
    s = await sarvam.summarise(
        NO_NETWORK, BRIEF, SHOP, LINES, hint="callback_later", note="after 5 pm"
    )
    assert (s.outcome, s.headline) == ("callback_later", "Call back after 5 pm")
    empty = await sarvam.summarise(NO_NETWORK, BRIEF, SHOP, [])
    assert empty.outcome == "no_answer"


@pytest.mark.anyio
async def test_the_opener_falls_back_to_english(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(*_: object, **__: object) -> str:
        raise sarvam.SarvamBusy("503")

    monkeypatch.setattr(sarvam, "chat", down)
    said, en = await sarvam.make_opener(NO_NETWORK, BRIEF, "kn", record())
    assert "recorded" in said and said == en
    back, _ = await sarvam.make_opener(NO_NETWORK, BRIEF, "kn", record(callback=True))
    assert "calling back" in back
