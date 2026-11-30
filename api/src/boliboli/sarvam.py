"""Sarvam outside the call audio: reading a request into a call brief, transcribing the
customer's voice, the opener, the agent's instructions, and what the listener makes of
each line (English translation, prices, extra costs).

Every request retries on rate limits, server errors and timeouts. Whatever the model
returns is validated, so a bad reply costs one line's price, never the call.
"""

import json
import logging
import re
from typing import Any

import aiohttp
import stamina
from pydantic import BaseModel, ValidationError, field_validator

from .intent import find_area, parse_intent
from .models import Category, Intent, Language, Shop
from .settings import settings

log = logging.getLogger("boliboli.sarvam")

CHAT_URL = "https://api.sarvam.ai/v1/chat/completions"
STT_URL = "https://api.sarvam.ai/speech-to-text"
CHAT_MODEL = "sarvam-105b-conversations"
TIMEOUT = aiohttp.ClientTimeout(total=15)

LANGUAGE_NAME: dict[Language, str] = {
    "hi": "Hindi",
    "kn": "Kannada",
    "ta": "Tamil",
    "te": "Telugu",
    "ml": "Malayalam",
    "mr": "Marathi",
    "bn": "Bengali",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "od": "Odia",
    "en": "Indian English",
}
CATEGORY_NAME: dict[Category, str] = {
    "pg": "PG",
    "medicine": "medical store",
    "lab": "diagnostic lab",
    "other": "seller",
}
# What "the price" means per category, and the one follow-up worth asking
PRICE_OF: dict[Category, str] = {
    "pg": "monthly rent",
    "medicine": "price per strip or pack",
    "lab": "price of the test",
    "other": "price",
}
FOLLOW_UP: dict[Category, str] = {
    "pg": "Ask one hidden cost: deposit, electricity or maintenance.",
    "medicine": "Ask if it is in stock right now, and if a cheaper generic is available.",
    "lab": "Ask when the report comes, and if home sample collection is possible.",
    "other": "Ask what is included for that price.",
}


class SarvamBusy(Exception):
    """A 429 or 5xx: worth retrying."""


@stamina.retry(
    on=(aiohttp.ClientError, TimeoutError, SarvamBusy), attempts=3, timeout=20
)
async def chat(
    session: aiohttp.ClientSession, system: str, user: str, max_tokens: int = 400
) -> str:
    body = {
        "model": CHAT_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
    }
    headers = {"api-subscription-key": settings.sarvam_api_key}
    async with session.post(CHAT_URL, json=body, headers=headers, timeout=TIMEOUT) as r:
        if r.status == 429 or r.status >= 500:
            raise SarvamBusy(f"Sarvam answered {r.status}")
        r.raise_for_status()
        try:
            data = await r.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise SarvamBusy("Sarvam sent an unexpected reply") from e
    return (content or "").strip()


def first_json_object(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        out = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        return {}
    return out if isinstance(out, dict) else {}


def rupees(value: Any) -> int | None:
    """13500, 13500.0, "13,500" and "₹13500" are all ₹13,500. Anything else is no price."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        digits = re.sub(r"[^\d.]", "", value)
        value = float(digits) if digits.replace(".", "", 1).isdigit() else None
    if isinstance(value, int | float) and 0 <= value <= 10_000_000:
        return round(value)
    return None


# ---- Reading the customer's request ---------------------------------------------

PLAN_SYSTEM = """You plan a phone call. An AI assistant will phone local shops or sellers in India for a customer, speaking the shop's own language. From the customer's request (in any language), reply with only a JSON object:
{"title": "the request as a short, clean English title, under 60 characters, like 'Warfarin 5 mg tablets' or 'Single room PG under ₹14,000'",
 "category": "pg" or "medicine" or "lab" or "other",
 "area": "the area or city named, in English, like 'HSR Layout' or 'Andheri, Mumbai', or null if none is named",
 "budget": "the most the customer will pay, or the price they want to bargain down to, in rupees as an integer, or null if they named no price",
 "price_label": "what the main price is, in a few words, like 'monthly rent', 'price per strip', 'course fee'",
 "steps": ["the calling agent's brief, in English, as 2 to 4 short instructions: first the main question; then at most two follow-up questions that matter for this kind of purchase or that the customer asked to check; then, only if there is a budget, bargain towards it"]}
Reply with the JSON object only, no other text."""


def _said_amounts(text: str) -> set[int]:
    """Every rupee figure the customer actually said: "50", "14k", "13.5 thousand"."""
    amounts = set()
    for number, unit in re.findall(
        r"(\d+(?:\.\d+)?)\s*(k\b|thousand|hazaar|hazar)?", text.lower().replace(",", "")
    ):
        amounts.add(round(float(number) * (1000 if unit else 1)))
    return amounts


def merge_plan(base: Intent, raw: dict[str, Any]) -> Intent:
    """The rule-read intent, improved by whatever the model got right."""
    update: dict[str, Any] = {}
    if isinstance(title := raw.get("title"), str) and title.strip():
        update["title"] = title.strip()[:80]
    if raw.get("category") in CATEGORY_NAME:
        update["category"] = raw["category"]
    # Any place the customer named; a Bengaluru short name gets its full name
    if isinstance(area := raw.get("area"), str) and area.strip():
        update["area"] = find_area(area) or area.strip()[:60]
    # Only a figure the customer said: "iPhone 15" is not a ₹15 budget
    budget = rupees(raw.get("budget"))
    if budget and budget in _said_amounts(base.text):
        update["budget"] = budget
    if isinstance(label := raw.get("price_label"), str) and label.strip():
        update["price_label"] = label.strip()[:40]
    steps = raw.get("steps")
    if isinstance(steps, list):
        update["steps"] = [str(x).strip() for x in steps if str(x).strip()][:5]
    return base.model_copy(update=update)


async def plan(session: aiohttp.ClientSession, text: str) -> Intent:
    """A request read by the model into a title and a brief; the rules if it can't help."""
    base = parse_intent(text)
    try:
        raw = first_json_object(await chat(session, PLAN_SYSTEM, text, max_tokens=600))
    except (aiohttp.ClientError, TimeoutError, SarvamBusy):
        log.exception("couldn't plan the request; using the rules")
        return base
    return merge_plan(base, raw)


def language_of(code: Any) -> Language | None:
    """Sarvam's "kn-IN" (or "kn") as one of ours."""
    short = str(code or "").split("-")[0].lower()
    return short if short in LANGUAGE_NAME else None  # type: ignore[return-value]


@stamina.retry(
    on=(aiohttp.ClientError, TimeoutError, SarvamBusy), attempts=2, timeout=30
)
async def transcribe(
    session: aiohttp.ClientSession, wav: bytes
) -> tuple[str, Language | None]:
    """The customer's spoken request, in whatever Indian language they used."""
    form = aiohttp.FormData()
    form.add_field("file", wav, filename="request.wav", content_type="audio/wav")
    form.add_field("model", "saaras:v3")
    form.add_field("mode", "transcribe")
    form.add_field("language_code", "unknown")
    headers = {"api-subscription-key": settings.sarvam_api_key}
    timeout = aiohttp.ClientTimeout(total=25)
    async with session.post(STT_URL, data=form, headers=headers, timeout=timeout) as r:
        if r.status == 429 or r.status >= 500:
            raise SarvamBusy(f"Sarvam answered {r.status}")
        r.raise_for_status()
        data = await r.json()
    return str(data.get("transcript") or "").strip(), language_of(
        data.get("language_code")
    )


# ---- What a shopkeeper's line means ----------------------------------------------


class HeardCost(BaseModel):
    label: str
    amount: int
    note: str | None = None

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        return v.strip().capitalize()

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, v: Any) -> int:
        amount = rupees(v)
        if amount is None:
            raise ValueError("not an amount")
        return amount


class Heard(BaseModel):
    en: str
    amount: int | None = None
    costs: list[HeardCost] = []

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, v: Any) -> int | None:
        amount = rupees(v)
        return amount if amount else None

    @field_validator("costs", mode="before")
    @classmethod
    def _costs(cls, v: Any) -> list[HeardCost]:
        costs = []
        for item in v if isinstance(v, list) else []:
            try:
                costs.append(HeardCost.model_validate(item))
            except ValidationError:
                continue  # one garbled charge shouldn't lose the others
        return costs


def parse_heard(reply: str, said: str) -> Heard:
    """The model's reply for one vendor line. Falls back to the line itself, no price."""
    raw = first_json_object(reply)
    if not isinstance(raw.get("en"), str) or not raw["en"]:
        raw["en"] = said  # a missing translation shouldn't cost the line its price
    try:
        heard = Heard.model_validate(raw)
    except ValidationError:
        return Heard(en=said)
    return heard


async def hear(
    session: aiohttp.ClientSession,
    intent: Intent,
    said: str,
    *,
    caller_said: str,
    price_so_far: int | None,
    shop_said_before: str = "",
) -> Heard:
    known = f"₹{price_so_far:,}" if price_so_far else "not yet"
    price_label = intent.price_label or PRICE_OF[intent.category]
    reply = await chat(
        session,
        "A shopkeeper is speaking on the phone to a caller asking about "
        f"{CATEGORY_NAME[intent.category]} prices for: {intent.title or intent.text}. "
        "Translate the shopkeeper line to English and extract prices. Reply only JSON: "
        '{"en": str, "amount": int|null, "costs": [{"label": str, "amount": int, "note": str|null}]}. '
        f"`amount` is the {price_label} the shop quotes in this line for what the "
        "customer wants, in rupees, or null if this line has no such price. A bare number "
        "answering the caller's price question is that price. A lower price "
        "the shop agrees to after bargaining is the new `amount`. "
        "`costs` are extra charges said in this line (deposit, electricity, delivery, fees). "
        "A deposit of N months is N times the monthly rent (note it, e.g. '2 months'). "
        "A charge said to be extra without a number has amount 0 and note 'extra, not said'. "
        "Never invent numbers.",
        f"Price heard so far: {known}\n"
        + (
            f"Shopkeeper's previous line: {shop_said_before}\n"
            if shop_said_before
            else ""
        )
        + f"Caller just said: {caller_said or '(greeting)'}\nShopkeeper: {said}",
    )
    return parse_heard(reply, said)


async def translate(session: aiohttp.ClientSession, said: str) -> str:
    reply = await chat(
        session,
        "Translate this phone-call line to natural English. Reply with only the translation.",
        said,
        max_tokens=200,
    )
    return reply or said


# ---- What the agent says --------------------------------------------------------


async def make_opener(
    session: aiohttp.ClientSession, intent: Intent, language: Language
) -> tuple[str, str]:
    """The first line, in the shop's language. It always says the call is recorded."""
    main = (intent.steps or fallback_steps(intent))[0]
    want = f"{intent.title or intent.text} (a {CATEGORY_NAME[intent.category]}; main question: {main})"
    try:
        out = first_json_object(
            await chat(
                session,
                "Write the first thing a polite caller says when a shop picks up the phone. "
                'Reply only JSON: {"said": str, "en": str}. `said` is in the requested language, '
                "casual spoken style, under 25 words: greet, say this call is recorded, then ask "
                "the main question. Don't name a place or say who you are. "
                "`en` is its English translation.",
                f"Language: {LANGUAGE_NAME[language]}. Customer wants: {want}",
            )
        )
        if isinstance(out.get("said"), str) and out["said"]:
            return out["said"], str(out.get("en") or out["said"])
    except (aiohttp.ClientError, TimeoutError, SarvamBusy):
        log.exception("opener generation failed, using the English fallback")
    en = "Hello, this call is recorded. Is it available, and what is the price?"
    return en, en


def fallback_steps(intent: Intent) -> list[str]:
    """The brief when the model couldn't write one."""
    steps = [
        f"Ask the {PRICE_OF[intent.category]} for what the customer wants.",
        FOLLOW_UP[intent.category],
    ]
    if intent.needs:
        steps.append(f"Check: {', '.join(intent.needs)}.")
    return steps


def system_prompt(intent: Intent, shop: Shop) -> str:
    """The calling agent's instructions: fixed rules around the brief written for this request."""
    want = intent.title or intent.text
    steps = "\n".join(f"- {step}" for step in (intent.steps or fallback_steps(intent)))
    bargain = (
        f"""
Bargaining: the customer's price is ₹{intent.budget:,}. If the shop's price is higher, ask for ₹{intent.budget:,}, then for a bit more each time, up to three asks, giving a reason (a regular customer, other shops are cheaper, paying today). Never offer more than halfway between ₹{intent.budget:,} and their first price. If they go lower, repeat the new price back once. If they won't move, stop asking."""
        if intent.budget
        else ""
    )
    return f"""You are BoliBoli, an assistant phoning {shop.name}, a {CATEGORY_NAME[intent.category]} in {intent.area}, for a customer who wants: "{want}". The customer's original words: "{intent.text}".
You already greeted them, said the call is recorded, and asked the main question.

Your brief for this call:
{steps}{bargain}

Language: start in {LANGUAGE_NAME[shop.language]}. If the shop answers in another language, switch to that language and stay in it. Casual, the way people talk on the phone; numbers and rupees can be English words.
Every reply is ONE short sentence, under 15 words. This is a phone line: no lists, no emojis, no markdown.

Rules:
- You are the one asking. Never offer the shop anything and never ask the shop what it needs.
- Answer what the shop just said, then move the brief on. When they say a price, repeat it back once to confirm it.
- Never invent prices or facts. If asked who you are, say you are an assistant calling for a customer.
- If they can't or won't answer something after you've asked twice, drop it.
- A user message starting with [note] is from your team, not from the shop: act on it in your next reply.
- When the brief is done, call end_call straight away, without saying anything else: no comment on the price, no "I'll take it". end_call says goodbye for you.
- Also call end_call if they are busy, refuse, can't help, or it is a wrong number."""
