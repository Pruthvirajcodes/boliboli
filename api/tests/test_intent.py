import pytest

from boliboli.intent import parse_budget, parse_intent


@pytest.mark.parametrize(
    ("text", "category", "area"),
    [
        (
            "single room PG available in Koramangala under 14k",
            "pg",
            "Koramangala",
        ),  # "avai-lab-le"
        ("dolo 650 tablets in stock in Indiranagar", "medicine", "Indiranagar"),
        ("blood test slot today in HSR Layout", "lab", "HSR Layout"),
        ("hostel room near Whitefield", "pg", "Whitefield"),
    ],
)
def test_category_and_area(text: str, category: str, area: str) -> None:
    intent = parse_intent(text)
    assert (intent.category, intent.area) == (category, area)


@pytest.mark.parametrize(
    ("text", "budget"),
    [
        ("under 14k", 14000),
        ("upto 13.5k", 13500),
        ("max 12500", 12500),
        ("14 hazaar tak", 14000),
        ("cheap please", None),
    ],
)
def test_budget(text: str, budget: int | None) -> None:
    assert parse_budget(text) == budget


def test_needs_are_whole_words() -> None:
    assert parse_intent("PG with AC and wifi").needs == ["Wi-Fi", "AC"]
    assert parse_intent("PG near the academy").needs == []  # "ac" inside a word
