"""Finding shops in live mode, with Apify and the store faked: no network, made-up numbers."""

from datetime import timedelta
from typing import Any, cast

import aiohttp
import pytest

from boliboli import discovery
from boliboli.discovery import MapsFinder, normalise_phone, parse_places
from boliboli.models import Brief
from boliboli.settings import settings

BRIEF = Brief(
    title="Dolo 650",
    item="dolo 650",
    call="pharmacy",
    area="Indiranagar",
    city="Bengaluru",
    goal="stock and price",
    scenario="med-common",
)
TESTS = "+919800000001:hi:Test Medicals,+919800000002:kn:Test Pharma"


def place(i: int, **more: Any) -> dict[str, Any]:
    return {
        "title": f"Pharmacy {i}",
        "phoneUnformatted": f"+91984500000{i}",
        "phone": f"098450 0000{i}",
        "address": f"{i} Main Road, Indiranagar",
        "totalScore": 4.0,
        "reviewsCount": 10,
        "neighborhood": "Indiranagar, HAL 2nd Stage",
        "city": "Bengaluru",
        "placeId": f"p{i}",
        "rank": i,
        "permanentlyClosed": False,
        "temporarilyClosed": False,
        **more,
    }


class FakeStore:
    def __init__(self) -> None:
        self.saved: dict[str, list[dict[str, Any]]] = {}

    def cached_places(
        self, key: str, max_age: timedelta
    ) -> list[dict[str, Any]] | None:
        assert max_age == timedelta(days=1)
        return self.saved.get(key)

    def save_places(self, key: str, places: list[dict[str, Any]]) -> None:
        self.saved[key] = places


@pytest.fixture
def maps(monkeypatch: pytest.MonkeyPatch) -> list[Brief]:
    """Apify answers with three places; the list records each search made."""
    searches: list[Brief] = []

    async def fake(_: aiohttp.ClientSession, brief: Brief) -> list[dict[str, Any]]:
        searches.append(brief)
        return [place(1), place(2), place(3, phoneUnformatted=None, phone=None)]

    monkeypatch.setattr(discovery, "search_maps", fake)
    monkeypatch.setattr(settings, "apify_token", "token")
    monkeypatch.setattr(settings, "test_shops", TESTS)
    monkeypatch.setattr(settings, "dial_real_shops", False)
    return searches


@pytest.mark.parametrize(
    ("raw", "phone"),
    [
        ("+919845012345", "+919845012345"),
        ("098450 12345", "+919845012345"),
        ("98450-12345", "+919845012345"),
        ("080 4123 4567", "+918041234567"),  # a Bengaluru landline with its STD code
        ("+91 80 4123 4567", "+918041234567"),
        ("1800 123 4567", None),  # toll-free: a call centre, not a shop
        ("+1 415 555 2671", None),  # not Indian
        ("12345", None),
        ("call us", None),
        ("", None),
        (None, None),
    ],
)
def test_normalise_phone(raw: Any, phone: str | None) -> None:
    assert normalise_phone(raw) == phone


def test_places_keep_a_phone_drop_closed_and_repeats_and_follow_googles_order() -> None:
    items = [
        place(3, rank=3),
        place(1, rank=1, totalScore=3.1),
        place(2, rank=2, temporarilyClosed=True),
        place(4, rank=4, phoneUnformatted="+919845000001"),  # same number as place 1
        place(5, rank=5, phoneUnformatted="1800 123 4567", phone=None),
        place(
            6, rank=6, phoneUnformatted=None, phone="098450 00006", neighborhood=None
        ),
        place(
            7, rank=1, totalScore=4.9, reviewsCount=500
        ),  # ties on rank: better rated
        "garbage",
    ]
    shops = parse_places(cast(list[dict[str, Any]], items), BRIEF)
    assert [s.name for s in shops] == [
        "Pharmacy 7",
        "Pharmacy 1",
        "Pharmacy 3",
        "Pharmacy 6",
    ]
    first = shops[0]
    assert (first.id, first.phone, first.source) == ("maps-p7", "+919845000007", "maps")
    assert (first.area, first.language, first.rating) == ("Indiranagar", "kn", 4.9)
    assert shops[-1].area == "Indiranagar" and shops[-1].phone == "+919845000006"


@pytest.mark.anyio
async def test_by_default_shops_are_found_but_only_test_numbers_are_dialled(
    maps: list[Brief],
) -> None:
    found = await MapsFinder(FakeStore()).find(BRIEF)
    assert [s.phone for s in found.shops] == ["+919800000001", "+919800000002"]
    assert {s.source for s in found.shops} == {"test"}
    assert found.note == (
        "Found 2 pharmacy places near Indiranagar on Google Maps. "
        "Test mode: calling the test numbers instead."
    )
    assert len(maps) == 1


@pytest.mark.anyio
async def test_real_shops_are_dialled_only_when_switched_on(
    maps: list[Brief], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "dial_real_shops", True)
    found = await MapsFinder(FakeStore()).find(BRIEF)
    assert [s.phone for s in found.shops] == ["+919845000001", "+919845000002"]
    assert found.note == "Found 2 pharmacy places near Indiranagar on Google Maps."


@pytest.mark.anyio
async def test_a_query_is_searched_once_a_day(maps: list[Brief]) -> None:
    store = FakeStore()
    finder = MapsFinder(store)
    await finder.find(BRIEF)
    await finder.find(BRIEF.model_copy(update={"title": "Dolo again"}))
    assert len(maps) == 1 and list(store.saved) == ["pharmacy|indiranagar|bengaluru"]
    await finder.find(BRIEF.model_copy(update={"area": "HSR Layout"}))
    assert len(maps) == 2


@pytest.mark.anyio
async def test_a_failed_lookup_says_so_and_never_invents_shops(
    maps: list[Brief], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(*_: object) -> list[dict[str, Any]]:
        raise TimeoutError

    monkeypatch.setattr(discovery, "search_maps", down)
    found = await MapsFinder(FakeStore()).find(BRIEF)
    assert {s.source for s in found.shops} == {
        "test"
    } and "couldn't look up" in found.note
    monkeypatch.setattr(settings, "dial_real_shops", True)
    found = await MapsFinder(FakeStore()).find(BRIEF)
    assert found.shops == [] and "couldn't look up" in found.note


@pytest.mark.anyio
async def test_without_a_token_only_the_test_numbers_are_known(
    maps: list[Brief], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "apify_token", "")
    found = await MapsFinder(FakeStore()).find(BRIEF)
    assert len(found.shops) == 2 and found.note == "Calling the test numbers."
    assert maps == []


def test_test_shops_parse_and_their_tags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "test_shops",
        "+919800000001:kn:Sri Lakshmi PG, +919800000002::,"
        "+919800000003:hi:Apollo: Main Road:medicine,+919800000004:hi:Green Nest:pg,"
        "+919800000005:ta:Fix It:other",
    )
    pg = BRIEF.model_copy(update={"scenario": "rent-pg", "area": "HSR Layout"})
    assert [(s.id, s.name, s.language, s.area) for s in discovery.test_shops(pg)] == [
        ("test-0001", "Sri Lakshmi PG", "kn", "HSR Layout"),  # untagged: every request
        ("test-0002", "Shop 0002", "hi", "HSR Layout"),
        ("test-0004", "Green Nest", "hi", "HSR Layout"),  # tagged pg
    ]
    assert [s.name for s in discovery.test_shops(BRIEF)][-1] == "Apollo: Main Road"
    repair = BRIEF.model_copy(update={"scenario": "repair-ac", "area": ""})
    shops = discovery.test_shops(repair)
    assert [s.name for s in shops][-1] == "Fix It" and len(shops) == 3
    assert {s.area for s in shops} == {"Bengaluru"} and {s.source for s in shops} == {
        "test"
    }


def test_a_place_inside_the_search_term_is_said_only_once() -> None:
    brief = BRIEF.model_copy(
        update={"call": "pharmacy near Indiranagar Bengaluru", "area": "Indiranagar"}
    )
    assert discovery.what_to_search(brief) == "pharmacy"
    plain = BRIEF.model_copy(update={"call": "pharmacy", "area": "Indiranagar"})
    assert discovery.query_key(brief) == discovery.query_key(plain)


@pytest.mark.anyio
async def test_a_chat_switched_to_real_calls_dials_the_shops_found(
    maps: list[Brief], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "dial_real_shops", False)
    found = await MapsFinder(FakeStore()).find(BRIEF, real=True)
    assert [s.phone for s in found.shops] == ["+919845000001", "+919845000002"]
    found = await MapsFinder(FakeStore()).find(BRIEF, real=False)
    assert {s.source for s in found.shops} == {"test"}
