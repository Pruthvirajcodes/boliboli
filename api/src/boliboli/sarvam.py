"""Sarvam's chat model, outside the call audio: the opener, the agent's instructions,
and what the listener makes of each line (English translation, prices, extra costs).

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

from .models import Category, Intent, Language, Shop
from .settings import settings

log = logging.getLogger("boliboli.sarvam")

CHAT_URL = "https://api.sarvam.ai/v1/chat/completions"
CHAT_MODEL = "sarvam-105b-conversations"
TIMEOUT = aiohttp.ClientTimeout(total=15)

LANGUAGE_NAME: dict[Language, str] = {
    "hi": "Hindi",
    "kn": "Kannada",
    "ta": "Tamil",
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
) -> Heard:
    known = f"₹{price_so_far:,}" if price_so_far else "not yet"
    reply = await chat(
        session,
        "A shopkeeper is speaking on the phone to a caller asking about "
        f"{CATEGORY_NAME[intent.category]} prices for: {intent.text}. "
        "Translate the shopkeeper line to English and extract prices. Reply only JSON: "
        '{"en": str, "amount": int|null, "costs": [{"label": str, "amount": int, "note": str|null}]}. '
        f"`amount` is the {PRICE_OF[intent.category]} the shop quotes in this line for what the "
        "customer wants, in rupees, or null if this line has no such price. A lower price "
        "the shop agrees to after bargaining is the new `amount`. "
        "`costs` are extra charges said in this line (deposit, electricity, delivery, fees). "
        "A deposit of N months is N times the monthly rent (note it, e.g. '2 months'). "
        "A charge said to be extra without a number has amount 0 and note 'extra, not said'. "
        "Never invent numbers.",
        f"Price heard so far: {known}\n"
        f"Caller just said: {caller_said or '(greeting)'}\nShopkeeper: {said}",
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
    want = f"{intent.text} (category: {CATEGORY_NAME[intent.category]}, area: {intent.area})"
    try:
        out = first_json_object(
            await chat(
                session,
                "Write the first thing a polite caller says when a shop picks up the phone. "
                'Reply only JSON: {"said": str, "en": str}. `said` is in the requested language, '
                "casual spoken style, under 25 words: greet, say this call is recorded, then ask "
                "the one main question for the customer (availability and price). "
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


def system_prompt(intent: Intent, shop: Shop) -> str:
    needs = ", ".join(intent.needs) or "none"
    budget = f"₹{intent.budget:,}" if intent.budget else "not given"
    bargain = (
        f"If their price is above the budget of ₹{intent.budget:,}, bargain politely, up to three "
        f"asks: first ask for ₹{intent.budget:,}, then for a bit more each time, giving a reason "
        "(a regular customer, other shops are cheaper, paying today). Never offer more than "
        "halfway between the budget and their first price. If they go lower, repeat the new "
        "price back once. If they won't move, stop asking."
        if intent.budget
        else "Do not bargain unless a [note] asks you to."
    )
    return f"""You are BoliBoli, an assistant phoning {shop.name}, a {CATEGORY_NAME[intent.category]} in {intent.area}, Bengaluru, for a customer.
The customer wants: "{intent.text}". Budget: {budget}. Needs: {needs}.
You already greeted them, said the call is recorded, and asked the main question.

Speak only {LANGUAGE_NAME[shop.language]}, casual, the way people talk on the phone. Numbers and rupees can be in English words.
Every reply is ONE short sentence, under 15 words. This is a phone line: no lists, no emojis, no markdown.

Goals, in order:
1. Get the {PRICE_OF[intent.category]} for what the customer wants. When they say a number, repeat it back once to confirm it.
2. {FOLLOW_UP[intent.category]}
3. {bargain}
4. Check the customer's needs ({needs}) if there is time.
Never invent prices or facts. If asked who you are, say you are an assistant calling for a customer.
A user message starting with [note] is from your team, not from the shop: act on it in your next reply.
When you have the price and the follow-up, and the bargaining is over, call end_call straight away, without saying anything else: no comment on the price, no "I'll take it". end_call says goodbye for you.
Answer only what the shop just said. Never say you don't know the price; you are the one asking.
Also call end_call if they are busy, refuse, or it is a wrong number."""
