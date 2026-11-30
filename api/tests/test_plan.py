"""Reading a request into a call brief, and the voice following the shop's language."""

import pytest
from fastapi.testclient import TestClient

from boliboli import main
from boliboli.intent import parse_intent
from boliboli.models import Language, Shop
from boliboli.pipeline import script_language
from boliboli.sarvam import merge_plan, system_prompt

SHOP = Shop(id="s1", name="Apollo", phone="+91", area="Koramangala", language="hi")


def test_the_model_improves_what_the_rules_read() -> None:
    base = parse_intent(
        "mujhe HSR mein AI growth course chahiye 200 rupaye ka, 50 tak bargain karo"
    )
    intent = merge_plan(
        base,
        {
            "title": "AI growth course",
            "category": "other",
            "area": "HSR",
            "budget": 50,
            "price_label": "course fee",
            "steps": ["Ask the course fee.", "Ask what it includes.", " "],
        },
    )
    assert (intent.title, intent.category, intent.area, intent.budget) == (
        "AI growth course",
        "other",
        "HSR Layout",
        50,
    )
    assert intent.steps == ["Ask the course fee.", "Ask what it includes."]


def test_the_model_cant_invent_a_budget_or_a_category() -> None:
    base = parse_intent("iPhone 15 screen repair")
    intent = merge_plan(base, {"budget": 15000, "category": "phones", "area": None})
    assert (intent.budget, intent.category, intent.area) == (
        None,
        "other",
        "Koramangala",
    )


def test_a_place_outside_bengaluru_is_kept() -> None:
    base = parse_intent("2bhk flat in Andheri under 30k")
    intent = merge_plan(base, {"area": "Andheri, Mumbai", "budget": 30000})
    assert (intent.area, intent.budget) == ("Andheri, Mumbai", 30000)


def test_a_garbled_plan_leaves_the_rules_alone() -> None:
    base = parse_intent("PG in HSR under 12k")
    assert merge_plan(base, {}) == base


def test_the_prompt_carries_the_brief_and_the_bargain() -> None:
    intent = merge_plan(
        parse_intent("warfarin tablets under 200 rs"),
        {"title": "Warfarin tablets", "steps": ["Ask the price per strip."]},
    )
    prompt = system_prompt(intent, SHOP)
    assert "- Ask the price per strip." in prompt
    assert "₹200" in prompt and "Bargaining" in prompt
    assert "start in Hindi" in prompt


def test_without_a_brief_the_prompt_falls_back_to_the_category() -> None:
    prompt = system_prompt(parse_intent("dolo tablets"), SHOP)
    assert "price per strip or pack" in prompt and "Bargaining" not in prompt


@pytest.mark.parametrize(
    ("text", "current", "language"),
    [
        ("ಸರಿ, ಎಷ್ಟು ಆಗುತ್ತೆ?", "hi", "kn"),  # the shop switched to Kannada
        ("ठीक है, कितने का है?", "kn", "hi"),
        ("ठीक आहे", "mr", "mr"),  # Devanagari stays Marathi in a Marathi call
        ("Okay, how much is it?", "hi", "en"),
        ("₹200", "hi", None),  # no letters: no switch
        ("Dolo 650 ठीक है", "hi", "hi"),  # a brand name inside Hindi
    ],
)
def test_the_voice_follows_the_script(
    text: str, current: Language, language: Language | None
) -> None:
    assert script_language(text, current) == language


def test_without_a_key_intent_uses_rules_and_transcribe_says_so() -> None:
    with TestClient(main.app) as client:
        assert client.get("/api/health").json()["transcribe"] is False
        intent = client.post("/api/intent", json={"text": "PG in HSR under 12k"}).json()
        assert (intent["category"], intent["area"], intent["title"]) == (
            "pg",
            "HSR Layout",
            "",
        )
        assert client.post("/api/transcribe", content=b"RIFF").status_code == 503
