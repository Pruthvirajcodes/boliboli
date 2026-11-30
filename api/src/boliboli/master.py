"""The master agent: it runs a customer's request from first word to final answer.

    read    what does this message want? ask a question, phone shops, or just reply
    decide  after a round of calls: finish, or phone more shops
    answer  arrange what the shops said into one answer

In each step Sarvam's model does the judging, guided by the playbook. Its reply is
always validated against plain rules (`rules_read`, `rules_decide`, `rules_answer`),
and anything it gets wrong or can't answer falls back to them, field by field, so a
bad reply or an outage never stalls a request.

The founder's rules live here: ask the customer at most once, the budget is
situational, and bargaining is off unless the customer explicitly asks for it.
"""

import logging
import re
from collections.abc import Callable
from typing import Any, Literal

import aiohttp
from pydantic import BaseModel, ValidationError

from . import playbook, sarvam
from .models import (
    QA,
    Answer,
    AnswerItem,
    Brief,
    CachedResult,
    CallRecord,
    CallSummary,
    Recommendation,
    Shop,
)
from .places import AREA_ALIASES, CITY_ALIASES, DEFAULT_CITY, canonical_city, locate
from .settings import settings

log = logging.getLogger("boliboli.master")

MAX_ROUNDS = 4
WHERE = "Which area and city?"
CAN_DO = (
    "I phone local shops and service providers for you and bring back what they say. "
    "Tell me what you need and where."
)


class CallbackPlan(BaseModel):
    call_id: str
    tell: str


class Context(BaseModel):
    # ("customer" | "master", text), everything before this message
    said: list[tuple[str, str]] = []
    brief: Brief | None = None
    # Every call so far in the thread
    records: list[CallRecord] = []
    # The master's last message was a question
    waiting: bool = False
    # The up-front questions for the current request were already asked, in any
    # earlier turn. They are asked once per request, never again.
    asked: bool = False
    # Recent item keys in the store, so the same thing gets the same key
    known_items: list[str] = []


class Read(BaseModel):
    action: Literal["ask", "call", "reply"]
    questions: list[str] = []
    say: str = ""
    brief: Brief | None = None
    fresh: bool = False
    more: bool = False
    callbacks: list[CallbackPlan] = []


class Decision(BaseModel):
    finish: bool
    thinking: str = ""
    ask: str | None = None
    callbacks: list[CallbackPlan] = []


# ---- Reading the customer's words -------------------------------------------------

JUST_CALL = re.compile(
    r"\b(just call|call now|skip|don'?t ask|bas call|no idea|don'?t know|whatever)\b",
    re.IGNORECASE,
)
BARGAIN = re.compile(
    r"bargain|negotiat|discount|haggle|kam kar|mol.?bhav|lowest you can", re.IGNORECASE
)
MORE = re.compile(
    r"\b(other shops?|more shops?|try more|not happy|someone else|aur|different)\b",
    re.IGNORECASE,
)
FRESH = re.compile(r"\b(fresh|call again|recheck|check again|latest)\b", re.IGNORECASE)
CHATTER = re.compile(
    r"^\W*(hi+|hello|hey|thanks?( a lot)?|thank you|ok(ay)?|namaste|great|nice|cool|"
    r"bye|good (morning|evening|night)|who are you|what can you do)\W*$",
    re.IGNORECASE,
)

_LIMIT = r"(?:under|below|upto|up to|max|within|around|budget(?: of| is)?|bargain to|down to)"
# Checked in order: "14k", "14 thousand", "2 lakh", "under 14000", "₹500", "500 rupees"
_BUDGETS: list[tuple[re.Pattern[str], int]] = [
    (
        re.compile(
            rf"(?:{_LIMIT}\s*)?(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)\s*k\b", re.IGNORECASE
        ),
        1000,
    ),
    (
        re.compile(
            rf"(?:{_LIMIT}\s*)?(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)\s*(?:thousand|hazaar|hazar)\b",
            re.IGNORECASE,
        ),
        1000,
    ),
    (
        re.compile(
            rf"(?:{_LIMIT}\s*)?(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?)\b",
            re.IGNORECASE,
        ),
        100_000,
    ),
    (
        re.compile(
            rf"{_LIMIT}\s*(?:₹|rs\.?)?\s*(\d[\d,]{{1,8}})\b"
            r"(?!\s*(?:km|mg|ml|min|minutes|hours?|days?|people|guests?|kg|plates?)\b)",
            re.IGNORECASE,
        ),
        1,
    ),
    (re.compile(r"(?:₹|\brs\.?)\s*(\d[\d,]{0,8})\b", re.IGNORECASE), 1),
    (re.compile(r"\b(\d[\d,]{0,8})\s*(?:rs|rupees|rupaye|rupay)\b", re.IGNORECASE), 1),
]


def budget_said(text: str) -> tuple[int, str] | None:
    """The budget in a request and the words that said it. "iPhone 13" is not ₹13."""
    for pattern, times in _BUDGETS:
        if m := pattern.search(text):
            amount = round(float(m.group(1).replace(",", "")) * times)
            if amount > 0:
                return amount, m.group(0).strip()
    return None


def parse_budget(text: str) -> int | None:
    found = budget_said(text)
    return found[0] if found else None


def _said_amounts(text: str) -> set[int]:
    """Every rupee figure the customer actually said: "50", "14k", "13.5 thousand"."""
    amounts = set()
    for number, unit in re.findall(
        r"(\d+(?:\.\d+)?)\s*(k\b|thousand|hazaar|hazar|lakhs?|lacs?)?",
        text.lower().replace(",", ""),
    ):
        times = 100_000 if unit.startswith("la") else 1000 if unit else 1
        amounts.add(round(float(number) * times))
    return amounts


# Words that say nothing about the thing itself
_FILLER = frozenset(
    re.findall(
        r"\w+",
        "a an the i we me my our for in near at around on of to with and or is are be am "
        "need needed want wanted looking look find get give some someone somebody any "
        "please pls can could you would like available availability price cost rate how "
        "much tell do does have has there it this that just call now urgent urgently "
        "today tomorrow tonight asap immediately mujhe mujhko hume chahiye chahie hai "
        "hain ka ki ke ko mein se kya bhi ek kal aaj abhi nearby area city shop shops "
        "store stores under below upto max within budget rs rupees inr",
    )
)


def _place_tokens(text: str) -> set[str]:
    """The words of whatever place the text names, by its name or a short one."""
    lower = text.lower()
    area, city = locate(text)
    names = [n for n in (area, city) if n]
    names += [k for k, v in {**AREA_ALIASES, **CITY_ALIASES}.items() if v in names]
    names += [
        k
        for k in (*AREA_ALIASES, *CITY_ALIASES)
        if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", lower)
    ]
    return {t for n in names for t in re.findall(r"\w+", n.lower())}


def item_key(text: str) -> str:
    """The thing itself, for matching earlier answers: lower-case, no punctuation, no
    filler, place or budget words, plurals folded. "Dolo 650 tablets in HSR" and
    "dolo 650 tablet" are the same item."""
    lower = text.lower()
    for pattern, _ in _BUDGETS:
        lower = pattern.sub(" ", lower)
    lower = JUST_CALL.sub(" ", lower)
    places = _place_tokens(text)
    seen: list[str] = []
    for token in re.findall(r"[^\W_]+", lower):
        if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        if token in _FILLER or token in places or token in seen:
            continue
        seen.append(token)
    return " ".join(seen[:6])


def _verbatim(text: str, phrase: str) -> str | None:
    """A phrase as the customer wrote it, if it is in their words at all."""
    m = re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE)
    return m.group(0) if m else None


def _emphasis(
    text: str, scenario: playbook.Scenario, area: str, city: str | None
) -> list[str]:
    """The customer's own words that matter most: the place, the budget, the thing."""
    out: list[str] = []
    places = [area, *(k for k, v in AREA_ALIASES.items() if v == area)] if area else []
    if city:
        places += [city, *(k for k, v in CITY_ALIASES.items() if v == city)]
    place = next((p for p in (_verbatim(text, n) for n in places) if p), None)
    if place:
        out.append(place)
    if budget := budget_said(text):
        out.append(budget[1])
    words = sorted(
        (w for w in scenario.words if not w.startswith("~")), key=len, reverse=True
    )
    for word in words:
        said = _verbatim(text, word)
        if said and not any(said.lower() in o.lower() for o in out):
            out.append(said)
        if len(out) >= 4:
            break
    return out


def _title(text: str) -> str:
    clean = re.sub(r"\s+", " ", JUST_CALL.sub("", text)).strip(" ,.;:-")
    clean = clean[:1].upper() + clean[1:]
    return clean[:80] or "Request"


def _customer_text(ctx: Context, text: str) -> str:
    return " \n".join([*(t for role, t in ctx.said if role == "customer"), text])


def rules_brief(text: str) -> Brief:
    """The brief the rules can write from a request, using its playbook scenario."""
    scenario = playbook.best(text)
    area, city = locate(text)
    budget = parse_budget(text)
    policy: Literal["never", "if_asked", "say_upfront"] = (
        "never"
        if scenario.budget == "never"
        else "say_upfront"
        if scenario.budget == "matters" and budget
        else "if_asked"
    )
    return Brief(
        title=_title(text),
        item=item_key(text) or scenario.name.lower(),
        call=scenario.call,
        area=area,
        city=city or DEFAULT_CITY,
        goal=scenario.done,
        known=[f'The customer said: "{text.strip()}"'],
        budget=budget,
        budget_policy=policy,
        bargain=bool(BARGAIN.search(text)),
        complete_when=scenario.done,
        price_kind=scenario.price,
        reuse_hours=scenario.reuse,
        scenario=scenario.id,
        emphasis=_emphasis(text, scenario, area, city),
    )


def _new_request(text: str) -> Read:
    scenario = playbook.best(text)
    area, city = locate(text)
    brief = rules_brief(text)
    questions = [] if area or city else [WHERE]
    questions += [a.q for a in scenario.ask if not a.answered_in(text)]
    questions = questions[:3]
    if questions and not JUST_CALL.search(text):
        say = (
            "Before I call, one quick thing."
            if len(questions) == 1
            else ("Before I call, a few quick things.")
        )
        return Read(action="ask", questions=questions, say=say, brief=brief)
    return Read(action="call", brief=brief)


def _open_question(ctx: Context) -> CallRecord | None:
    """The latest call that ended on a shop's question, if that shop wasn't phoned since."""
    asked = list(open_questions(ctx.records).values())
    return asked[-1] if asked else None


def _with_reply(ctx: Context, brief: Brief, text: str) -> Brief:
    """The brief with what the customer just said folded in."""
    update: dict[str, Any] = {}
    asked = next((t for role, t in reversed(ctx.said) if role == "master"), "")
    heard = (
        f'Asked "{asked}", the customer said: "{text.strip()}"'
        if asked
        else (f'The customer also said: "{text.strip()}"')
    )
    update["known"] = [*brief.known, heard][-10:]
    if not brief.area:
        area, city = locate(text)
        if not area and not city and WHERE in asked:
            area, city = locate(f"in {text.strip()[:1].upper()}{text.strip()[1:]}")
        if area:
            update["area"] = area
        if city:
            update["city"] = city
    if brief.budget is None and (budget := parse_budget(text)):
        update["budget"] = budget
        if brief.budget_policy != "never":
            scenario = playbook.BY_ID.get(brief.scenario)
            if scenario is not None and scenario.budget == "matters":
                update["budget_policy"] = "say_upfront"
    if BARGAIN.search(text):
        update["bargain"] = True
    return brief.model_copy(update=update)


def rules_read(ctx: Context, text: str) -> Read:
    brief = ctx.brief
    if brief is None:
        if CHATTER.match(text):
            return Read(action="reply", say=CAN_DO)
        return _new_request(text)

    # "Try other shops" is never an answer to a shop's question
    moving_on = bool(MORE.search(text) or FRESH.search(text))
    if ctx.waiting and not moving_on:
        if record := _open_question(ctx):
            # A shop asked something and the customer has now answered: phone it back
            return Read(
                action="call",
                brief=_with_reply(ctx, brief, text),
                callbacks=[CallbackPlan(call_id=record.call_id, tell=text.strip())],
            )
        # We asked up front, once. Whatever they said, we call now.
        return Read(action="call", brief=_with_reply(ctx, brief, text))

    if CHATTER.match(text):
        return Read(action="reply", say="Anything else you want me to call about?")
    if FRESH.search(text):
        return Read(action="call", brief=brief, fresh=True)
    if MORE.search(text):
        return Read(action="call", brief=brief, more=True)
    scenario = playbook.best(text)
    strong = playbook._score(scenario, text.lower()) >= 2
    if strong and scenario.kind != "general" and scenario.id != brief.scenario:
        return _new_request(text)
    return Read(action="call", brief=_with_reply(ctx, brief, text), more=True)


# ---- Between rounds ---------------------------------------------------------------

NOT_CONNECTED = {"no_answer", "busy", "failed", "voicemail", "ivr", "wrong_number"}
WHAT_HAPPENED: dict[str, str] = {
    "callback_later": "{shop} said to call back {when}.",
    "not_owner": "The owner wasn't in at {shop}.",
    "person_unavailable": "The right person wasn't there at {shop}.",
    "not_available": "{shop} doesn't have it.",
    "needs_info": "{shop} asked something I couldn't answer.",
    "refused": "{shop} didn't want to talk.",
    "busy": "{shop} was busy.",
    "no_answer": "{shop} didn't pick up.",
    "voicemail": "{shop} went to voicemail.",
    "ivr": "{shop} only has a recorded menu.",
    "wrong_number": "{shop} was a wrong number.",
    "failed": "The call to {shop} didn't go through.",
}


def _outcome(record: CallRecord) -> str:
    return record.summary.outcome if record.summary else "failed"


def _happened(record: CallRecord) -> str:
    template = WHAT_HAPPENED.get(_outcome(record), "")
    when = (record.summary.callback_at if record.summary else None) or "later"
    return template.format(shop=record.shop.name, when=when)


def rules_decide(
    brief: Brief, records: list[CallRecord], round_no: int, shops_left: int
) -> Decision:
    this_round = [r for r in records if r.round == round_no] or records
    answered = [r for r in this_round if _outcome(r) == "answered"]
    total_answered = sum(_outcome(r) == "answered" for r in records)
    thinking = f"{len(answered)} of {len(this_round)} answered."
    others = [r for r in this_round if _outcome(r) != "answered"]
    if others:
        thinking += " " + _happened(others[0])

    connected = [r for r in this_round if _outcome(r) not in NOT_CONNECTED]
    stuck = [r for r in connected if _outcome(r) == "needs_info"]
    if stuck and len(stuck) * 2 >= len(connected):
        first = stuck[0]
        question = (first.summary.question if first.summary else None) or (
            first.summary.headline if first.summary else ""
        )
        return Decision(
            finish=True, thinking=thinking, ask=f"{first.shop.name} asked: {question}"
        )
    # Enough once a full round's worth of shops has answered
    enough = total_answered >= settings.calls_per_round
    if shops_left <= 0 or round_no >= MAX_ROUNDS or enough:
        return Decision(finish=True, thinking=thinking)
    more = min(shops_left, settings.calls_per_round)
    return Decision(finish=False, thinking=f"{thinking} Trying {more} more.")


# ---- The final answer -------------------------------------------------------------

ORDER = {"answered": 0, "not_available": 1, "callback_later": 2, "needs_info": 3}
NO_SUMMARY = CallSummary(outcome="failed", headline="The call didn't complete.")


def _money(summary: CallSummary) -> str:
    assert summary.price is not None
    unit = summary.price.unit.strip()
    if unit and not unit.startswith(("/", "per ", "a ", "an ", "for ", "each")):
        unit = f"a {unit}"  # "month" reads as "₹13,000 a month"
    return f"₹{summary.price.amount:,} {unit}".strip()


def rules_answer(
    brief: Brief, turn: int, records: list[CallRecord], cached: list[CachedResult]
) -> Answer:
    # A shop phoned twice is shown once, as its latest call
    latest: dict[str, CallRecord] = {}
    for record in records:
        latest.pop(record.shop.phone, None)
        latest[record.shop.phone] = record
    rows: list[tuple[str, Shop, CallSummary]] = [
        (r.call_id, r.shop, r.summary or NO_SUMMARY) for r in latest.values()
    ]
    rows += [(c.id, c.shop, c.summary) for c in cached if c.shop.phone not in latest]

    answered = [row for row in rows if row[2].outcome == "answered"]
    if answered and all(row[2].price for row in answered):
        answered.sort(key=lambda row: row[2].price.amount if row[2].price else 0)
    rest = sorted(
        (row for row in rows if row[2].outcome != "answered"),
        key=lambda row: ORDER.get(row[2].outcome, 4),
    )
    items = [
        AnswerItem(
            ref=ref,
            shop_name=shop.name,
            phone=shop.public_phone,
            outcome=summary.outcome,
            headline=summary.headline,
            lines=summary.details,
            chip=summary.chip,
        )
        for ref, shop, summary in [*answered, *rest]
    ]

    shops = "shop" if len(rows) == 1 else "shops"
    priced = sorted(
        (row for row in answered if row[2].price),
        key=lambda row: row[2].price.amount if row[2].price else 0,
    )
    recommendation = None
    if not rows:
        lead = "I couldn't find a shop to phone for this."
    elif not answered:
        lead = f"None of the {len(rows)} {shops} could answer."
    else:
        lead = f"{len(answered)} of {len(rows)} {shops} answered."
        if len(priced) >= 2 and len(priced) == len(answered):
            ref, shop, summary = priced[0]
            lead += f" Lowest is {_money(summary)} at {shop.name}."
            recommendation = Recommendation(
                ref=ref, shop_name=shop.name, reason="Lowest price heard"
            )

    notes = [
        f"{shop.name} asked: {summary.question or summary.headline} "
        "Tell me and I'll call them back."
        for _, shop, summary in rows
        if summary.outcome == "needs_info"
    ]
    if rows and not records:
        notes.append("These are from earlier calls. Say 'call again' for fresh ones.")
    if brief.scenario == "urgent-ambulance":
        notes.append("For a life-threatening emergency also dial 108 (free).")
    return Answer(
        turn=turn,
        lead=lead,
        recommendation=recommendation,
        items=items,
        note=" ".join(notes) or None,
    )


# ---- The same three steps, judged by Sarvam's model --------------------------------

READ_SYSTEM = """You are the planner for BoliBoli. BoliBoli phones local shops and service providers in India for a customer, in the shop's language, and reports back. You never make the calls: you read what the customer wants and prepare the call agent's brief.

Choose one action for the customer's latest message:
- "ask": key details are missing that a shop will CERTAINLY ask before it can answer (the playbook lists them). Ask 1 to 3 short questions in plain words. Never ask for something the customer already said. Never ask twice: if you already asked questions in this conversation, call. If the customer says to just call, call.
- "call": phone shops. Also when the customer wants other shops ("more": true), wants fresh calls instead of earlier answers ("fresh": true), or has answered something a shop asked (put that call in "callbacks" with what to tell the shop).
- "reply": no call is needed (a greeting, thanks, or something a phone call to a shop cannot answer). Put one or two sentences in "say".

Rules for the brief:
- The budget is situational. For rent, a hall or a tutor it shapes the answer: "say_upfront" or "if_asked". For a medicine, a regulated price or an emergency it is irrelevant: "never". "budget" is only a rupee figure the customer said, else null.
- "bargain" is true only if the customer explicitly asked to bargain or get a discount. Otherwise false: the agent just gets the shop's price.
- "item": the thing itself in 2 to 5 lower-case English words, with no place, budget or date ("single room pg", "dolo 650 tablet"). If it is the same thing as one of the known items, use that exact string.
- "call": what to type into Google Maps to find the right shops ("pharmacy", "PG", "AC repair").
- "known": facts about the customer the agent may tell a shop, each a short English sentence.
- "shop_questions": what the shop will likely ask, each with the answer if the customer gave it, otherwise the answer "not known, check with the customer".
- "emphasis": 2 to 4 short phrases copied exactly from the customer's own words (the thing, the place, the budget).

Reply with ONLY a JSON object, no other text:
{"action": "ask" | "call" | "reply", "questions": [], "say": "", "fresh": false, "more": false, "callbacks": [{"call_id": "", "tell": ""}], "scenario": "the playbook id that fits best", "brief": {"title": "the request as a short clean English title", "item": "", "call": "", "area": "the neighbourhood, or empty", "city": "", "goal": "the one thing to find out", "known": [], "shop_questions": [{"q": "", "a": ""}], "budget": null, "budget_policy": "never" | "if_asked" | "say_upfront", "bargain": false, "complete_when": "what counts as a complete answer", "emphasis": []}}"""

DECIDE_SYSTEM = """You are the planner for BoliBoli, which phones local shops in India for a customer. A round of calls has just ended. Decide whether to finish or phone more shops.
- Finish when the customer has enough to act on (usually two or more complete answers; one is enough in an emergency), or when more calls would hit the same wall.
- If most shops asked the same thing that only the customer knows, finish and put that question in "ask". Otherwise "ask" is null.
- "callbacks": shops to phone again right now, only when you already know the answer to what they asked. Usually empty.
- "thinking": one or two short honest sentences for the customer about what happened and what you will do next, like "2 of 3 only open Monday. Trying 3 more." Never invent facts.
Reply with ONLY a JSON object: {"finish": true | false, "thinking": "", "ask": null, "callbacks": [{"call_id": "", "tell": ""}]}"""

ANSWER_SYSTEM = """You write BoliBoli's final answer to a customer after phoning local shops in India for them. Arrange the shops in the order most useful for this request: the best option first, shops that could not answer last. Use only facts from the results. Never invent a price, a time or a name. Plain words, no field labels, no markdown.
Reply with ONLY a JSON object:
{"lead": "one sentence that answers the customer", "recommend": {"ref": "", "reason": "one short reason"} or null, "items": [{"ref": "", "headline": "one line", "lines": ["a few short plain lines: extra costs, conditions, timings"]}], "note": "what the customer should do next, or null"}
Recommend only when one option is clearly best for what the customer asked; otherwise null. Include every ref exactly once."""


def _rupees(value: Any) -> int | None:
    """14000, 14000.0, "14,000" and "₹14000" are all ₹14,000. Anything else is no figure."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        digits = re.sub(r"[^\d.]", "", value)
        value = float(digits) if digits.replace(".", "", 1).isdigit() else None
    if isinstance(value, int | float) and 0 < value <= 100_000_000:
        return round(value)
    return None


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any, limit: int) -> str | None:
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def _texts(value: Any, count: int, limit: int) -> list[str]:
    return [t for t in (_text(x, limit) for x in _list(value)) if t][:count]


def open_questions(records: list[CallRecord]) -> dict[str, CallRecord]:
    """Calls that may be called back, by call id: a shop's latest call, when it ended
    on a question only the customer can answer. A shop already phoned again (or one
    that refused, was a wrong number, or answered) is never in here."""
    latest: dict[str, CallRecord] = {}
    for record in records:
        latest[record.shop.phone] = record
    return {
        r.call_id: r
        for r in latest.values()
        if r.summary is not None and r.summary.outcome == "needs_info"
    }


_WORD = re.compile(r"[^\W\d_]{3,}")


def _from_known(suggested: str, known: list[str]) -> str | None:
    """What may be told to a shop mid-turn: the customer's own known facts that the
    model's suggestion is about, word for word. Never the model's text."""
    about = set(_WORD.findall(suggested.lower()))
    picked = [k for k in known if about & set(_WORD.findall(k.lower()))]
    return "; ".join(picked)[:300] or None


def _callbacks(
    value: Any, records: list[CallRecord], tell: Callable[[str], str | None]
) -> list[CallbackPlan]:
    """The callbacks the model asked for that are allowed: only to a shop whose last
    call ended on a question, once per shop, and with `tell` taken from the customer
    (`tell` maps the model's suggestion to the customer's words, or to nothing)."""
    allowed = open_questions(records)
    plans: list[CallbackPlan] = []
    phones: set[str] = set()
    for item in _list(value):
        try:
            plan = CallbackPlan.model_validate(item)
        except ValidationError:
            continue
        record = allowed.get(plan.call_id)
        if record is None or record.shop.phone in phones:
            continue
        told = tell(plan.tell)
        if not told or not told.strip():
            continue
        phones.add(record.shop.phone)
        plans.append(CallbackPlan(call_id=plan.call_id, tell=told.strip()))
    return plans


def merge_brief(
    base: Brief, raw: Any, customer_text: str, scenario_id: Any = None
) -> Brief:
    """The rules' brief, improved by whatever the model got right."""
    raw = raw if isinstance(raw, dict) else {}
    update: dict[str, Any] = {}
    scenario = playbook.BY_ID.get(scenario_id) if isinstance(scenario_id, str) else None
    if scenario is not None and scenario.id != base.scenario:
        update.update(
            scenario=scenario.id, price_kind=scenario.price, reuse_hours=scenario.reuse
        )
    for name, limit in (
        ("title", 80),
        ("call", 60),
        ("goal", 300),
        ("complete_when", 300),
    ):
        if value := _text(raw.get(name), limit):
            update[name] = value
    if (item := _text(raw.get("item"), 60)) and (key := item_key(item)):
        update["item"] = key
    if area := _text(raw.get("area"), 60):
        update["area"] = area
    if city := _text(raw.get("city"), 40):
        update["city"] = canonical_city(city)
    if known := _texts(raw.get("known"), 8, 200):
        update["known"] = [*base.known, *(k for k in known if k not in base.known)][:10]
    questions = []
    for qa in _list(raw.get("shop_questions")):
        try:
            questions.append(QA.model_validate(qa))
        except ValidationError:
            continue
    if questions:
        update["shop_questions"] = questions[:6]
    # Only a figure the customer said: "iPhone 15" is not a ₹15 budget
    budget = _rupees(raw.get("budget"))
    if budget and budget in _said_amounts(customer_text):
        update["budget"] = budget
    if raw.get("budget_policy") in ("never", "if_asked", "say_upfront"):
        update["budget_policy"] = raw["budget_policy"]
    # Bargaining needs the customer's explicit ask, seen by the rules too
    update["bargain"] = raw.get("bargain") is True and bool(
        BARGAIN.search(customer_text)
    )
    emphasis = [
        said
        for said in (
            _verbatim(customer_text, p) for p in _texts(raw.get("emphasis"), 5, 40)
        )
        if said
    ]
    if emphasis:
        update["emphasis"] = emphasis
    brief = base.model_copy(update=update)
    if brief.budget is None and brief.budget_policy == "say_upfront":
        brief = brief.model_copy(update={"budget_policy": "if_asked"})
    return brief


def _calls_made(records: list[CallRecord]) -> str:
    lines = []
    for r in records:
        s = r.summary or NO_SUMMARY
        line = f"- {r.call_id} {r.shop.name}: {s.outcome}. {s.headline}"
        if s.details:
            line += " (" + "; ".join(s.details[:4]) + ")"
        if s.question:
            line += f' The shop asked: "{s.question}"'
        if s.callback_at:
            line += f" Call back: {s.callback_at}."
        lines.append(line)
    return "\n".join(lines) or "(none yet)"


async def read(session: aiohttp.ClientSession, ctx: Context, text: str) -> Read:
    """What the customer's message asks of us."""
    try:
        english = text if text.isascii() else await sarvam.translate(session, text)
    except Exception:
        log.exception("couldn't translate the request; reading it as it is")
        english = text
    rules = rules_read(ctx, english)
    customer_text = _customer_text(ctx, text) + " \n" + english
    if rules.brief is not None and english != text:
        # Emphasis is shown on the customer's own words, not on our translation
        kept = [e for e in rules.brief.emphasis if _verbatim(text, e)]
        rules.brief = rules.brief.model_copy(update={"emphasis": kept})
    scenarios = (
        playbook.around(ctx.brief.scenario, english)
        if ctx.brief
        else playbook.select(english, 6)
    )
    talk = "\n".join(
        f"{'Customer' if role == 'customer' else 'You'}: {said}"
        for role, said in ctx.said[-8:]
    )
    user = (
        (f"Conversation so far:\n{talk}\n\n" if talk else "")
        + f"Calls already made:\n{_calls_made(ctx.records)}\n\n"
        + (
            f"Known items: {', '.join(ctx.known_items[:20])}\n\n"
            if ctx.known_items
            else ""
        )
        + "Playbook for requests like this:\n"
        + "\n".join(s.brief() for s in scenarios)
        + f"\n\nCustomer's latest message: {text}"
        + (f"\n(In English: {english})" if english != text else "")
    )
    try:
        raw = sarvam.first_json_object(
            await sarvam.chat(session, READ_SYSTEM, user, max_tokens=900)
        )
    except Exception:
        log.exception("the model couldn't read the request; using the rules")
        return rules
    action = raw.get("action")
    if action not in ("ask", "call", "reply"):
        return rules

    base = rules.brief or ctx.brief
    brief = (
        merge_brief(base, raw.get("brief"), customer_text, raw.get("scenario"))
        if base is not None
        else None
    )
    questions = _texts(raw.get("questions"), 3, 160)
    # Asked once already (now, or in an earlier turn of the same request), or told to
    # just call: call. A different need is a new request and may be asked about.
    same_need = (
        ctx.brief is not None
        and brief is not None
        and item_key(brief.item) == item_key(ctx.brief.item)
    )
    asked_already = ctx.waiting or (ctx.asked and same_need)
    if action == "ask" and (
        asked_already or JUST_CALL.search(english) or not questions
    ):
        action = "call" if brief is not None else rules.action
    if action == "reply":
        say = _text(raw.get("say"), 400)
        return (
            Read(action="reply", say=say or CAN_DO)
            if say or rules.action == "reply"
            else rules
        )
    if brief is None:
        return rules
    if action == "ask":
        return Read(
            action="ask",
            questions=questions,
            say=_text(raw.get("say"), 200) or "",
            brief=brief,
        )
    # Whatever the model wants to tell a shop, the shop hears the customer's own reply
    callbacks = (
        _callbacks(raw.get("callbacks"), ctx.records, lambda _model: text)
        or rules.callbacks
    )
    # The rules call any follow-up they can't place "more shops". The model read the
    # whole conversation: when it says whether this is that, it is believed.
    said_more = raw.get("more")
    more = said_more if isinstance(said_more, bool) else rules.more
    return Read(
        action="call",
        brief=brief,
        fresh=raw.get("fresh") is True or rules.fresh,
        more=more and not callbacks,
        callbacks=callbacks,
    )


async def decide(
    session: aiohttp.ClientSession,
    brief: Brief,
    records: list[CallRecord],
    round_no: int,
    shops_left: int,
) -> Decision:
    """After a round: finish, or phone more shops. The caps are enforced here."""
    rules = rules_decide(brief, records, round_no, shops_left)
    if shops_left <= 0 or round_no >= MAX_ROUNDS:
        return rules
    user = (
        f"The request: {brief.title}\nA complete answer: {brief.complete_when}\n\n"
        f"Calls so far (round {round_no} just ended):\n{_calls_made(records)}\n\n"
        f"Shops not phoned yet: {shops_left}. Rounds left: {MAX_ROUNDS - round_no}. "
        f"A round is up to {settings.calls_per_round} calls."
    )
    try:
        raw = sarvam.first_json_object(
            await sarvam.chat(session, DECIDE_SYSTEM, user, max_tokens=300)
        )
    except Exception:
        log.exception("the model couldn't decide the next round; using the rules")
        return rules
    if not isinstance(raw.get("finish"), bool):
        return rules
    stuck = any(_outcome(r) == "needs_info" for r in records)
    ask = _text(raw.get("ask"), 300) if stuck else None
    return Decision(
        finish=raw["finish"] or ask is not None,
        thinking=_text(raw.get("thinking"), 240) or rules.thinking,
        ask=ask or rules.ask,
        # Mid-turn nobody has spoken to the customer: a shop may only be told what
        # the customer already said (brief.known), never an answer the model made up
        callbacks=_callbacks(
            raw.get("callbacks"), records, lambda m: _from_known(m, brief.known)
        ),
    )


async def answer(
    session: aiohttp.ClientSession,
    brief: Brief,
    turn: int,
    records: list[CallRecord],
    cached: list[CachedResult],
) -> Answer:
    """The final answer for a turn. Facts always come from the records, never the model."""
    rules = rules_answer(brief, turn, records, cached)
    if not rules.items:
        return rules
    results = []
    for item in rules.items:
        line = f"- ref {item.ref}, {item.shop_name}: {item.outcome}. {item.headline}"
        if item.lines:
            line += " (" + "; ".join(item.lines[:5]) + ")"
        if item.chip:
            line += f" [{item.chip.label}]"
        results.append(line)
    user = (
        f"The customer asked for: {brief.title}\n"
        + (f"Their budget: ₹{brief.budget:,}\n" if brief.budget else "")
        + f"A complete answer: {brief.complete_when}\n\nResults:\n"
        + "\n".join(results)
    )
    try:
        raw = sarvam.first_json_object(
            await sarvam.chat(session, ANSWER_SYSTEM, user, max_tokens=900)
        )
    except Exception:
        log.exception("the model couldn't write the answer; using the rules")
        return rules
    by_ref = {item.ref: item for item in rules.items}
    items: list[AnswerItem] = []
    for entry in _list(raw.get("items")):
        ref = entry.get("ref") if isinstance(entry, dict) else None
        base = by_ref.pop(ref, None) if isinstance(ref, str) else None
        if base is None:
            continue  # a shop the model made up, or one it listed twice
        update: dict[str, Any] = {}
        if headline := _text(entry.get("headline"), 160):
            update["headline"] = headline
        if isinstance(entry.get("lines"), list):
            update["lines"] = _texts(entry["lines"], 5, 160)
        items.append(base.model_copy(update=update))
    items += by_ref.values()  # whatever the model left out, in the rules' order

    names = {item.ref: item.shop_name for item in rules.items}
    recommendation = rules.recommendation
    if "recommend" in raw:
        pick = raw["recommend"] if isinstance(raw["recommend"], dict) else {}
        reason = _text(pick.get("reason"), 200)
        ref = pick.get("ref")
        recommendation = (
            Recommendation(ref=ref, shop_name=names[ref], reason=reason)
            if isinstance(ref, str) and ref in names and reason
            else None
        )
    return Answer(
        turn=turn,
        lead=_text(raw.get("lead"), 300) or rules.lead,
        recommendation=recommendation,
        items=items,
        note=rules.note or _text(raw.get("note"), 300),
    )
