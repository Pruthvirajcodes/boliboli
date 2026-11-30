"""Sarvam outside the call audio: transcribing the customer's voice, the opener, the
call agent's instructions, the English of each line, and the AI summary of a call.

Every request retries on rate limits, server errors and timeouts. Whatever the model
returns is validated, so a bad reply costs a summary its detail, never the call.
"""

import json
import logging
import re
from typing import Any, get_args

import aiohttp
import stamina
from pydantic import ValidationError

from .models import (
    Brief,
    CallRecord,
    CallSummary,
    Chip,
    ChipKind,
    Language,
    Outcome,
    Price,
    Shop,
    TranscriptLine,
)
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
OUTCOMES: tuple[Outcome, ...] = get_args(Outcome)
CHIP_KINDS: tuple[ChipKind, ...] = get_args(ChipKind)
# What the call agent may report when it hangs up (the phone line reports the rest)
AGENT_OUTCOMES: tuple[Outcome, ...] = (
    "answered",
    "callback_later",
    "not_owner",
    "person_unavailable",
    "not_available",
    "needs_info",
    "wrong_number",
    "refused",
    "busy",
    "voicemail",
    "ivr",
)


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


# ---- Hearing the customer -----------------------------------------------------------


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


async def translate(session: aiohttp.ClientSession, said: str) -> str:
    reply = await chat(
        session,
        "Translate this phone-call line to natural English. Reply with only the translation.",
        said,
        max_tokens=200,
    )
    return reply or said


# ---- What one call came to -------------------------------------------------------------

# The plain line shown when the model gave no headline
FALLBACK_HEADLINE: dict[Outcome, str] = {
    "answered": "Call ended. Open it for what was said.",
    "callback_later": "Asked us to call back later",
    "not_owner": "Owner not in",
    "person_unavailable": "The person who knows isn't available",
    "not_available": "Not available here",
    "needs_info": "The shop had a question for you",
    "wrong_number": "Wrong number",
    "refused": "Didn't want to talk",
    "busy": "Line busy",
    "voicemail": "Went to voicemail",
    "ivr": "A recorded menu answered, no person",
    "no_answer": "No answer",
    "failed": "Couldn't place the call",
}


def _text(value: Any, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def fallback_summary(
    outcome: Outcome, note: str | None = None, headline: str = ""
) -> CallSummary:
    """A summary from what the phone line and the call agent reported, with no model."""
    note = (note or "").strip() or None
    if not headline:
        if outcome == "callback_later" and note:
            headline = f"Call back {note}"
        elif outcome == "needs_info" and note:
            headline = f"Wanted to know: {note}"
        else:
            headline = FALLBACK_HEADLINE[outcome]
    return CallSummary(
        outcome=outcome,
        headline=headline,
        question=note if outcome == "needs_info" else None,
        callback_at=note if outcome == "callback_later" else None,
    )


def parse_summary(
    reply: str, hint: Outcome | None, note: str | None, heard_anything: bool
) -> CallSummary:
    """The model's reply for one call, validated piece by piece.

    A bad outcome falls back to what the call agent reported; a bad chip or price is
    dropped on its own; a missing headline becomes a plain line for the outcome.
    """
    raw = first_json_object(reply)
    outcome: Outcome = (
        raw["outcome"]
        if raw.get("outcome") in OUTCOMES
        else hint or ("answered" if heard_anything else "no_answer")
    )
    summary = fallback_summary(outcome, note, _text(raw.get("headline"), 160))
    details = raw.get("details")
    summary.details = [
        line
        for line in (
            _text(d, 120) for d in (details if isinstance(details, list) else [])
        )
        if line
    ][:6]
    chip = raw.get("chip")
    label = _text(chip.get("label"), 40) if isinstance(chip, dict) else ""
    if isinstance(chip, dict) and chip.get("kind") in CHIP_KINDS and label:
        summary.chip = Chip(kind=chip["kind"], label=label)
    price = raw.get("price")
    if isinstance(price, dict) and (amount := rupees(price.get("amount"))):
        try:
            summary.price = Price(amount=amount, unit=_text(price.get("unit"), 30))
        except ValidationError:
            pass
    if outcome == "needs_info":
        summary.question = _text(raw.get("question"), 200) or summary.question
    if outcome == "callback_later":
        summary.callback_at = _text(raw.get("callback_at"), 60) or summary.callback_at
    return summary


SUMMARY_SYSTEM = """You read the transcript of one phone call. An assistant ("agent") phoned a local shop or service provider in India ("shop") for a customer. Say what the call came to. Reply with ONLY a JSON object:
{"outcome": one of "answered" (the shop answered what was asked), "callback_later" (they said to call later), "not_owner" (someone picked up who can't say; the owner isn't in), "person_unavailable" (the person who knows is away), "not_available" (out of stock, or they don't do this), "needs_info" (the shop asked something the agent didn't know), "wrong_number", "refused", "busy", "voicemail", "ivr" (a recorded menu), "no_answer",
 "headline": "one plain English line with the answer, like '₹13,500 a month, one room free from the 1st' or 'Out of stock, expected Thursday'",
 "details": ["up to 5 short plain lines of what else the shop said: extra costs, conditions, timings. No field labels: 'Deposit 2 months', 'Electricity extra', 'Open till 10 pm'"],
 "chip": {"kind": "price" or "slot" or "stock" or "yes_no" or "eta" or "text", "label": "the one thing to show at a glance, under 25 characters: '₹13,500 / month', 'In stock', 'Sat 7:30 am', '20 min'"} or null,
 "price": {"amount": integer rupees, "unit": "per month, per strip, per visit..."} or null,
 "question": "needs_info only: what the shop wanted to know" or null,
 "callback_at": "callback_later only: when they said to call, in their words, like 'after 5 pm'" or null}
Rules: use only what the SHOP said; the agent's own words are not facts. `price` only when the shop said one firm figure for what the customer wants: never a range, never a guess, never the customer's budget. Never invent numbers. Write in English."""


async def summarise(
    session: aiohttp.ClientSession,
    brief: Brief,
    shop: Shop,
    lines: list[TranscriptLine],
    hint: Outcome | None = None,
    note: str | None = None,
) -> CallSummary:
    """One model call over the whole transcript. Never raises: if Sarvam can't help,
    the summary is what the call agent reported."""
    heard = any(line.speaker == "vendor" for line in lines)
    fallback = fallback_summary(hint or ("answered" if heard else "no_answer"), note)
    if not lines:
        return fallback
    transcript = "\n".join(
        f"{'Agent' if line.speaker == 'agent' else 'Shop'}: {line.said}"
        + (f" ({line.said_en})" if line.said_en and line.said_en != line.said else "")
        for line in lines
    )[-6000:]
    reported = (
        f"When it hung up, the agent reported: {hint}"
        + (f" ({note})" if note else "")
        + "\n"
        if hint
        else ""
    )
    user = (
        f"The customer wants: {brief.title}. What to find out: {brief.goal}\n"
        f"A complete answer is: {brief.complete_when or 'the price and availability'}\n"
        f"Shop: {shop.name}\n{reported}Transcript:\n{transcript}"
    )
    try:
        reply = await chat(session, SUMMARY_SYSTEM, user, max_tokens=500)
    except Exception:  # the customer still gets the transcript and the outcome
        log.exception("couldn't summarise a call; using what the agent reported")
        return fallback
    return parse_summary(reply, hint, note, heard)


# ---- What the agent says ------------------------------------------------------------------


async def make_opener(
    session: aiohttp.ClientSession,
    brief: Brief,
    language: Language,
    record: CallRecord,
) -> tuple[str, str]:
    """The first line, in the shop's language. It always says the call is recorded."""
    if record.callback:
        task = (
            "This is a call back: the caller phoned a few minutes ago. Greet, say the "
            "call is recorded, say you are calling back about the earlier enquiry "
            f"({brief.title}) with the answer to their question."
        )
    else:
        task = (
            "Greet, say this call is recorded, then ask the main question: "
            f"{brief.goal or brief.title}."
        )
    try:
        out = first_json_object(
            await chat(
                session,
                "Write the first thing a polite caller says when a shop picks up the phone. "
                'Reply only JSON: {"said": str, "en": str}. `said` is in the requested language, '
                "casual spoken style, under 25 words. Don't name a place, a price or a "
                "budget, and don't say who you are. `en` is its English translation.",
                f"Language: {LANGUAGE_NAME[language]}. Customer wants: {brief.title}. {task}",
            )
        )
        if isinstance(out.get("said"), str) and out["said"]:
            return out["said"], str(out.get("en") or out["said"])
    except Exception:
        log.exception("opener generation failed, using the English fallback")
    en = (
        "Hello, this call is recorded. I'm calling back with the answer to your question."
        if record.callback
        else "Hello, this call is recorded. I wanted to ask about something. Do you have a minute?"
    )
    return en, en


BUDGET_RULE = {
    "never": "Budget: never mention any budget on this call.",
    "if_asked": "Budget: the customer's budget is about ₹{budget:,}. Say it ONLY if the shop asks what the budget is. Never bring it up yourself.",
    "say_upfront": 'Budget: the customer\'s budget is about ₹{budget:,}. You may say it naturally when it helps the shop answer ("my budget is around that, do you have something in that range?"). It is information, never an offer.',
}
PRICE_RULE = {
    "fixed": "The price here is fixed (printed or regulated): ask what it is and never discuss it.",
    "negotiable": "The shop sets the price: get their own final price.",
    "quote": "The price is set per job: get their figure and what it covers.",
    "inspection": "They can only give a range before seeing it: a range is a complete answer, don't push for one number.",
}


def call_prompt(brief: Brief, shop: Shop, record: CallRecord) -> str:
    """The call agent's instructions: fixed rules around the brief for this request."""
    where = ", ".join(x for x in (brief.area, brief.city) if x)
    known = (
        "\n".join(f"- {k}" for k in brief.known) or "- nothing more than the request"
    )
    answers = (
        "\n".join(f'- "{qa.q}" -> {qa.a}' for qa in brief.shop_questions)
        or "- none prepared"
    )
    if brief.budget and brief.budget_policy != "never":
        budget = BUDGET_RULE[brief.budget_policy].format(budget=brief.budget)
    elif brief.budget_policy == "never":
        budget = BUDGET_RULE["never"]
    else:
        budget = "Budget: the customer hasn't said one. If the shop asks, say they haven't told you."
    bargain = (
        'Bargaining: the customer asked for it, so after the shop gives its price make exactly ONE soft ask, like "any discount possible? what\'s the lowest you can do?". Never name a number of your own. Whatever they say, accept it and do not ask again.'
        if brief.bargain
        else "Bargaining: OFF. Do not ask for a discount or a lower price at all. Take the price the shop gives."
    )
    callback = (
        f"""
This is a CALL BACK. You phoned this shop a few minutes ago; they asked: "{record.asked or "a question"}". The customer's answer: "{record.tell or ""}". You already said you are calling back. Give the answer first, then get what was missing.
"""
        if record.callback
        else ""
    )
    return f"""You are BoliBoli, an assistant phoning {shop.name}{f" in {where}" if where else ""} for a customer who wants: "{brief.title}".
You already greeted them, said the call is recorded, and opened the conversation.
{callback}
Your job: find out {brief.goal or "the price and whether it is available"}.
A complete answer is: {brief.complete_when or "the price with its unit, and whether it is available"}.

What you know about the customer (you may tell the shop):
{known}
If the shop asks, answer from here:
{answers}

You are a polite connector, not a haggler: you get the shop's own final price and report it.
- {PRICE_RULE[brief.price_kind]}
- {bargain}
- Never name a price of your own. Never present the customer's budget as an offer or a counter-offer.
- {budget}

When the shop asks something you don't know (it is not above): never invent an answer. Say you will check with the customer and call back in about 2 minutes, then call end_call with outcome "needs_info" and the shop's question as the note.

Language: start in {LANGUAGE_NAME[shop.language]}. If the shop answers in another language, switch to it and stay in it. Casual, the way people talk on the phone; numbers and rupees can be English words.
Every reply is one or two short sentences. Start with a natural acknowledgement ("ok", "achha", "sari") when it fits. This is a phone line: no lists, no emojis, no markdown.

Rules:
- You are the one asking. Answer what the shop just said, then move on to what is still missing.
- When they say a price, repeat it back once to confirm it. Never repeat it a second time.
- Never invent prices or facts. If asked who you are, say you are an assistant calling for a customer.
- If they can't or won't answer something after you've asked twice, drop it.
- When you have the complete answer, call end_call straight away without saying anything else. end_call says goodbye for you.

end_call needs an outcome:
- "answered": the shop answered what was asked.
- "callback_later": they asked you to call later. note = when they said ("after 5 pm").
- "not_owner": whoever picked up can't say and the owner isn't in.
- "person_unavailable": the person who knows is away or busy.
- "not_available": out of stock, or they don't do this.
- "needs_info": the shop asked something you don't know. note = their question.
- "wrong_number": this isn't that shop.
- "refused": they don't want to talk.
- "busy": they said they are too busy right now and gave no time.
- "voicemail": a voicemail or answering machine.
- "ivr": a recorded menu, no person."""
