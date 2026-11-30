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
    if m := re.search(r"(?:under|below|upto|up to|max|₹)\s*(\d{4,6})", t):
        return int(m.group(1))
    return None


def parse_intent(text: str) -> Intent:
    lower = text.lower()
    category: Category = next(
        (
            c
            for c, words in CATEGORY_WORDS.items()
            if any(re.search(rf"\b{w}\b", lower) for w in words)
        ),
        "pg",
    )
    area = next((a for a in AREAS if a.lower() in lower), "Koramangala")
    needs = [label for key, label in NEEDS.items() if re.search(rf"\b{key}\b", lower)]
    return Intent(
        text=text, category=category, area=area, budget=parse_budget(text), needs=needs
    )
