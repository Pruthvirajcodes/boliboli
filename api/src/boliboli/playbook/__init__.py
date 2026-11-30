"""The master agent's playbook: short scenarios for the kinds of requests people make.

Each scenario is the judgement a good human caller would bring: what to ask the
customer before phoning, what the shop will ask back, whether the budget matters,
whether the price is fixed or open, what a complete answer is, and what goes wrong.

Only the few scenarios that fit a request are put in a prompt (`select`), because
the model's context is small. Without a model, the same scenarios drive the rules.
"""

import re
from dataclasses import dataclass
from typing import Literal

# Whether the customer's budget should shape the call
Budget = Literal["matters", "if_asked", "never"]
# fixed: printed or regulated, don't discuss it. negotiable: shops quote and may move.
# quote: the shop sets it per job. inspection: only a range until they see it.
Price = Literal["fixed", "negotiable", "quote", "inspection"]


@dataclass(frozen=True)
class Ask:
    """A detail to get from the customer before calling, if they haven't said it."""

    q: str
    # Patterns that mean it has been said already (used by the rules, not the model)
    have: tuple[str, ...] = ()

    def answered_in(self, text: str) -> bool:
        return any(re.search(p, text, re.IGNORECASE) for p in self.have)


def A(q: str, *have: str) -> Ask:
    return Ask(q, have)


# "They already said when": a day, a time or a date
WHEN = (
    r"\b(today|tomorrow|tonight|now|immediately|urgent|asap|morning|afternoon|evening|"
    r"weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday|kal|aaj|abhi|"
    r"parso|next week|this week|next month|this month|\d{1,2}\s*(am|pm)|"
    r"\d{1,2}(st|nd|rd|th)|january|february|march|april|may|june|july|august|"
    r"september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\b"
)
# "They already said how big the home is"
HOME_SIZE = (
    r"\b(\d\s*bhk|1rk|studio|\d+\s*(sq\.?\s*ft|sqft|rooms?|bedrooms?)|villa|duplex)\b"
)


@dataclass(frozen=True)
class Scenario:
    id: str
    kind: str
    # What the request is, in a few words
    name: str
    # Words that suggest it, matched whole and case-blind (English and Hinglish).
    # A leading ~ marks a weak hint that other scenarios share.
    words: tuple[str, ...]
    # Who to phone, as you would type it into Google Maps
    call: str
    # What to ask the customer up front, most important first
    ask: tuple[Ask, ...]
    # What the shop will likely ask back
    shop: tuple[str, ...]
    budget: Budget
    price: Price
    # What a complete answer looks like
    done: str
    # What goes wrong
    avoid: str
    # How long an answer stays worth reusing
    reuse: int = 168

    def brief(self) -> str:
        """The scenario as a few lines for a prompt."""
        ask = "; ".join(a.q for a in self.ask) or "nothing"
        shop = "; ".join(self.shop) or "nothing special"
        return (
            f"[{self.id}] {self.name}. Phone: {self.call}.\n"
            f"  Ask the customer if missing: {ask}\n"
            f"  The shop will ask: {shop}\n"
            f"  Budget: {BUDGET_NOTE[self.budget]} Price: {PRICE_NOTE[self.price]}\n"
            f"  Complete answer: {self.done}\n"
            f"  Careful: {self.avoid}"
        )


BUDGET_NOTE: dict[Budget, str] = {
    "matters": "it decides what fits, so it can be said to the shop.",
    "if_asked": "say it only if the shop asks.",
    "never": "irrelevant here, never mention it.",
}
PRICE_NOTE: dict[Price, str] = {
    "fixed": "fixed (printed MRP or a regulated rate).",
    "negotiable": "the shop quotes it and may have room.",
    "quote": "set per job; get their figure.",
    "inspection": "only a range until they see it; a range is a full answer.",
}

from . import daily, general, health, homes, people, urgent

SCENARIOS: tuple[Scenario, ...] = (
    *health.SCENARIOS,
    *homes.SCENARIOS,
    *daily.SCENARIOS,
    *people.SCENARIOS,
    *urgent.SCENARIOS,
    *general.SCENARIOS,
)
BY_ID: dict[str, Scenario] = {s.id: s for s in SCENARIOS}
GENERAL: tuple[Scenario, ...] = general.SCENARIOS


def _score(scenario: Scenario, text: str) -> int:
    """Whole-word hits. A phrase counts most; a "~word" is a weak hint that many
    scenarios share ("tablet", "repair"), so a specific name always outranks it."""
    score = 0
    for word in scenario.words:
        weak = word.startswith("~")
        word = word.lstrip("~")
        if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text):
            score += 1 if weak else 3 if " " in word else 2
    return score


def select(text: str, limit: int = 6) -> list[Scenario]:
    """The scenarios that fit a request, best first. Never empty: with no match, the
    general ones (a price, a stock check, a service visit, a booking)."""
    lower = text.lower()
    scored = [(s, _score(s, lower)) for s in SCENARIOS]
    hits = sorted((x for x in scored if x[1] > 0), key=lambda x: -x[1])
    if not hits:
        return list(GENERAL[:limit])
    return [s for s, _ in hits[:limit]]


def best(text: str) -> Scenario:
    return select(text, 1)[0]


def around(scenario_id: str, text: str = "", limit: int = 6) -> list[Scenario]:
    """A scenario already chosen for this conversation first, then whatever else fits
    the latest words."""
    first = BY_ID.get(scenario_id)
    if first is None:
        return select(text, limit)
    rest = [s for s in select(text, limit) if s is not first] if text else []
    return [first, *rest[: limit - 1]]
