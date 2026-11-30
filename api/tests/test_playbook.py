"""The playbook is data the agent's judgement rests on, so its shape is tested."""

import re

import pytest

from boliboli import playbook
from boliboli.playbook import SCENARIOS, Scenario


def test_there_are_80_to_100_scenarios_with_unique_ids() -> None:
    assert 80 <= len(SCENARIOS) <= 100
    assert len({s.id for s in SCENARIOS}) == len(SCENARIOS)
    assert not any(s.kind.startswith("~") or s.id.startswith("~") for s in SCENARIOS)


def test_the_playbook_covers_the_kinds_of_requests_people_make() -> None:
    assert {s.kind for s in SCENARIOS} >= {
        "medicine",
        "lab",
        "doctor",
        "rent",
        "repair",
        "home",
        "food",
        "education",
        "beauty",
        "events",
        "pets",
        "goods",
        "printing",
        "tailoring",
        "utilities",
        "second-hand",
        "urgent",
    }


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_every_scenario_is_complete(scenario: Scenario) -> None:
    assert scenario.words and scenario.call and scenario.done and scenario.avoid
    assert scenario.ask, "every scenario knows what to ask the customer"
    assert len(scenario.ask) <= 4 and scenario.shop
    assert all(w == w.lower() for w in scenario.words), "words are matched lower-case"
    for ask in scenario.ask:
        assert ask.q.endswith("?")
        for pattern in ask.have:
            re.compile(pattern)
    assert len(scenario.brief()) < 1100  # a handful must fit in a small prompt


@pytest.mark.parametrize(
    ("text", "scenario"),
    [
        ("dolo 650", "med-common"),
        ("warfarin 5mg tablets near Indiranagar", "med-prescription"),
        ("a single room PG in HSR under 14k", "rent-pg"),
        ("2bhk flat for rent in Andheri under 30k", "rent-flat"),
        ("someone to clean my 2BHK tomorrow", "home-cleaning"),
        ("maths tuition for class 8 near Indiranagar", "edu-tuition"),
        ("iPhone 13 screen repair", "repair-phone-screen"),
        ("my AC is not cooling, need a mechanic", "repair-ac"),
        ("thyroid blood test with home collection", "lab-blood"),
        ("need O negative blood urgently at Manipal hospital", "urgent-blood"),
        ("ambulance from Koramangala to St Johns", "urgent-ambulance"),
        ("bridal makeup artist for 12th December", "beauty-bridal"),
        ("1 kg eggless chocolate cake for tomorrow", "food-cake"),
        ("packers and movers from HSR to Whitefield", "home-packers-movers"),
        ("monthly tiffin service veg", "food-tiffin"),
        ("marriage hall for 300 guests in January", "event-venue"),
        ("20 litre water can delivery", "water-can"),
        ("blouse stitching by friday", "tailor"),
        ("sell my old iphone 12", "used-sell"),
        ("dog grooming this weekend", "pet-care"),
        ("cement rate today for 50 bags", "goods-building"),
        ("school admission for class 3", "edu-school"),
        ("need a doctor appointment tomorrow", "doc-appointment"),
        ("medicine shop near me", "med-common"),
        ("cat food 3 kg", "pet-care"),
    ],
)
def test_the_right_scenario_comes_first(text: str, scenario: str) -> None:
    assert playbook.best(text).id == scenario


def test_only_a_handful_go_into_a_prompt() -> None:
    picked = playbook.select("PG room in HSR with food, also need a plumber and a maid")
    assert 1 <= len(picked) <= 6
    assert len("\n".join(s.brief() for s in picked)) < 4000


def test_an_unknown_request_gets_the_general_scenarios() -> None:
    picked = playbook.select("zxqv blorp")
    assert picked and {s.kind for s in picked} == {"general"}


def test_what_the_customer_already_said_is_not_asked_again() -> None:
    pg = playbook.BY_ID["rent-pg"]
    text = "single room PG for a girl with food, moving in next week"
    assert [a.q for a in pg.ask if not a.answered_in(text)] == []
    bare = [a.q for a in pg.ask if not a.answered_in("PG in HSR under 14k")]
    assert bare[0] == "Single room or sharing?" and len(bare) == 4


def test_a_chosen_scenario_stays_first_on_a_follow_up() -> None:
    picked = playbook.around("rent-pg", "also check if a plumber is available")
    assert picked[0].id == "rent-pg" and "home-plumber" in [s.id for s in picked]
