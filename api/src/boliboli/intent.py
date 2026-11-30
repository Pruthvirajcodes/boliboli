"""Turn a spoken request into editable intent chips.

Plain rules, so it needs no keys and answers instantly. The user can edit every chip.
"""

import re

from .models import Category, Intent

AREAS = [
    "Koramangala",
    "HSR Layout",
    "Indiranagar",
    "BTM Layout",
    "Whitefield",
    "Jayanagar",
]
# Short names people say for an area
AREA_ALIASES = {"hsr": "HSR Layout", "btm": "BTM Layout", "indira nagar": "Indiranagar"}
NEEDS = {
    "power backup": "Power backup",
    "wifi": "Wi-Fi",
    "food": "Food",
    "ac": "AC",
    "attached bathroom": "Attached bathroom",
}
# Checked in order, as whole words: "available" must not match "lab".
CATEGORY_WORDS: dict[Category, tuple[str, ...]] = {
    "pg": ("pg", "room", "hostel", "rent"),
    "medicine": ("medicine", "tablet", "tablets", "dawai", "strip", "syrup"),
    "lab": ("lab", "test", "blood", "slot", "scan"),
}


def parse_budget(text: str) -> int | None:
    t = text.lower().replace(",", "")
    if m := re.search(r"(\d+(?:\.\d+)?)\s*k\b", t):
        return int(float(m.group(1)) * 1000)
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:thousand|hazaar|hazar)", t):
        return int(float(m.group(1)) * 1000)
    # A target: "under 14000", "budget ₹500", "bargain to 50rs"
    if m := re.search(
        r"(?:under|below|upto|up to|max|budget|bargain to|down to)\s*(?:₹|rs\.?)?\s*"
        r"(\d{2,6})\b(?!\s*(?:km|mg|min|minutes|hours?|days?)\b)",
        t,
    ):
        return int(m.group(1))
    # Otherwise the last amount said in rupees: "₹50", "rs 200", "50rs", "500 rupees"
    amounts = re.findall(r"(?:₹|\brs\.?)\s*(\d{1,6})\b", t) + re.findall(
        r"\b(\d{1,6})\s*(?:rs|rupees|rupaye|rupay)\b", t
    )
    if amounts:
        return int(amounts[-1])
    return None


def find_area(text: str) -> str | None:
    """The Bengaluru area named in some text, by full or short name."""
    lower = text.lower()
    return next((a for a in AREAS if a.lower() in lower), None) or next(
        (a for k, a in AREA_ALIASES.items() if re.search(rf"\b{k}\b", lower)), None
    )


def parse_intent(text: str) -> Intent:
    lower = text.lower()
    category: Category = next(
        (
            c
            for c, words in CATEGORY_WORDS.items()
            if any(re.search(rf"\b{w}\b", lower) for w in words)
        ),
        "other",  # anything else we can still phone a seller about
    )
    area = find_area(text) or "Koramangala"
    needs = [label for key, label in NEEDS.items() if re.search(rf"\b{key}\b", lower)]
    return Intent(
        text=text, category=category, area=area, budget=parse_budget(text), needs=needs
    )
