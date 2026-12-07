"""Finding shops to phone.

Google Maps, through Apify's `compass/crawler-google-places` actor: we search for what
to call ("pharmacy in Indiranagar") inside the city, keep the places that have a valid
Indian phone number, and cache each query for a day to save credits.

The safety switch is `DIAL_REAL_SHOPS`. While it is false (the default), shops are
still looked up and the master agent reports what it found, but the only numbers ever
returned for dialling are the consenting TEST_SHOPS.

Facebook: `apify/facebook-search-scraper` (searchType "pages-google") was tried once on
2026-11-30 for "PG accommodation" in "HSR Layout, Bengaluru". It took 79 s and returned
no items, at three times the per-result price of the Maps actor, so it is not used as
a source.
"""

import logging
import math
import re
from datetime import timedelta
from typing import Any, Protocol, get_args

import aiohttp
import phonenumbers
from phonenumbers import PhoneNumberType

from . import playbook
from .models import Brief, Language, Shop
from .places import language_for
from .settings import settings
from .threads import Found

log = logging.getLogger("boliboli.discovery")

ACTOR = "compass~crawler-google-places"
APIFY_URL = (
    f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
    "?timeout=90&maxItems=10"
)
APIFY_TIMEOUT = aiohttp.ClientTimeout(total=100)
MAX_PLACES = 10
CACHE_FOR = timedelta(days=1)
MAX_TEST_SHOPS = 12

# What a TEST_SHOPS category tag means in playbook kinds; "other" is every other kind
TAG_KINDS: dict[str, str] = {"pg": "rent", "medicine": "medicine", "lab": "lab"}
TAGS = (*TAG_KINDS, "other")
LANGUAGES: tuple[Language, ...] = get_args(Language)
# Numbers a shopkeeper answers: no toll-free lines, premium lines or call centres
DIALLABLE = {
    PhoneNumberType.MOBILE,
    PhoneNumberType.FIXED_LINE,
    PhoneNumberType.FIXED_LINE_OR_MOBILE,
}


class PlaceCache(Protocol):
    """The part of the store discovery uses."""

    def cached_places(
        self, key: str, max_age: timedelta
    ) -> list[dict[str, Any]] | None: ...

    def save_places(self, key: str, places: list[dict[str, Any]]) -> None: ...


def _kind(brief: Brief) -> str:
    scenario = playbook.BY_ID.get(brief.scenario)
    return scenario.kind.lstrip("~") if scenario else "general"


def test_shops(brief: Brief) -> list[Shop]:
    """The consenting numbers a request may call, from TEST_SHOPS.

    Each entry is phone:language:name, with an optional :category on the end
    ("+91…:hi:Comfort Stay PG:pg"). A tagged number only gets requests of its kind
    (pg, medicine, lab, or other for everything else); an untagged one gets them all.
    """
    kind = _kind(brief)
    shops = []
    for entry in filter(None, (e.strip() for e in settings.test_shops.split(","))):
        phone, language, name = (entry.split(":", 2) + ["", ""])[:3]
        head, _, tag = name.rpartition(":")
        if tag in TAGS:
            name = head
            wanted = TAG_KINDS.get(tag)
            if (wanted and wanted != kind) or (
                not wanted and kind in TAG_KINDS.values()
            ):
                continue
        lang: Language = next((x for x in LANGUAGES if x == language), "hi")
        last4 = re.sub(r"\D", "", phone)[-4:]
        shops.append(
            Shop(
                id=f"test-{last4}",
                name=name or f"Shop {last4}",
                phone=phone.strip(),
                area=brief.area or brief.city,
                language=lang,
                source="test",
            )
        )
    return shops[:MAX_TEST_SHOPS]


def normalise_phone(raw: Any) -> str | None:
    """An Indian shop's number as E.164 ("+918041234567"), or None if we shouldn't
    dial it: invalid, not Indian, toll-free or premium."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        number = phonenumbers.parse(raw, "IN")
    except phonenumbers.NumberParseException:
        return None
    if number.country_code != 91 or not phonenumbers.is_valid_number(number):
        return None
    if phonenumbers.number_type(number) not in DIALLABLE:
        return None
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def _number(value: Any) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def parse_places(items: list[dict[str, Any]], brief: Brief) -> list[Shop]:
    """Google Maps places as shops we could phone: open, with a valid number, each
    number once, in Google's order (rating × log(reviews) breaks ties)."""
    language = language_for(brief.city)
    ranked: list[tuple[float, float, Shop]] = []
    seen: set[str] = set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if item.get("permanentlyClosed") or item.get("temporarilyClosed"):
            continue
        phone = normalise_phone(item.get("phoneUnformatted")) or normalise_phone(
            item.get("phone")
        )
        name = str(item.get("title") or "").strip()
        if not phone or not name or phone in seen:
            continue
        seen.add(phone)
        hood = str(item.get("neighborhood") or "").split(",")[0].strip()
        rating = item.get("totalScore")
        rank = _number(item.get("rank")) or float(i + 1)
        quality = _number(rating) * math.log1p(_number(item.get("reviewsCount")))
        ranked.append(
            (
                rank,
                -quality,
                Shop(
                    id=f"maps-{item.get('placeId') or phone[-10:]}",
                    name=name[:80],
                    phone=phone,
                    area=hood or brief.area or brief.city,
                    language=language,
                    source="maps",
                    rating=float(rating) if isinstance(rating, int | float) else None,
                    address=str(item["address"])[:200] if item.get("address") else None,
                ),
            )
        )
    ranked.sort(key=lambda r: (r[0], r[1]))
    return [shop for _, _, shop in ranked]


def what_to_search(brief: Brief) -> str:
    """Who to phone, without a place: the model sometimes writes "pharmacy near
    Indiranagar Bengaluru", and the place is added once, below."""
    what = re.sub(
        r"\s+(?:near|in|at|around)\s+.*$", "", brief.call, flags=re.IGNORECASE
    )
    return what.strip() or brief.call


def query_key(brief: Brief) -> str:
    return "|".join(
        part.strip().lower() for part in (what_to_search(brief), brief.area, brief.city)
    )


async def search_maps(
    session: aiohttp.ClientSession, brief: Brief
) -> list[dict[str, Any]]:
    """One small Google Maps search. The area goes in the search string: as a
    locationQuery it returned the wrong neighbourhood."""
    what = what_to_search(brief)
    search = f"{what} in {brief.area}" if brief.area else what
    body = {
        "searchStringsArray": [search],
        "locationQuery": f"{brief.city}, India",
        "maxCrawledPlacesPerSearch": MAX_PLACES,
        "language": "en",
        "skipClosedPlaces": True,
    }
    # The token goes in a header so it never lands in a URL or a log line
    headers = {"Authorization": f"Bearer {settings.apify_token}"}
    async with session.post(
        APIFY_URL, json=body, headers=headers, timeout=APIFY_TIMEOUT
    ) as r:
        r.raise_for_status()
        items = await r.json()
    if not isinstance(items, list):
        return []
    return [i for i in items if isinstance(i, dict) and "error" not in i]


class MapsFinder:
    """Shops for a request: looked up on Google Maps, dialled only if allowed."""

    def __init__(self, store: PlaceCache) -> None:
        self.store = store

    async def places(self, brief: Brief) -> list[dict[str, Any]]:
        key = query_key(brief)
        cached = self.store.cached_places(key, CACHE_FOR)
        if cached is not None:
            return cached
        async with aiohttp.ClientSession() as session:
            items = await search_maps(session, brief)
        self.store.save_places(key, items)
        return items

    async def find(self, brief: Brief, real: bool | None = None) -> Found:
        """real: phone the shops found (None: the server's DIAL_REAL_SHOPS)."""
        real = settings.dial_real_shops if real is None else real
        tests = test_shops(brief)
        where = brief.area or brief.city
        if not settings.apify_token:
            if real:
                return Found(
                    [], "I can't look shops up here, so there is nobody to call."
                )
            return Found(tests, "Calling the test numbers.")
        try:
            found = parse_places(await self.places(brief), brief)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            log.warning("Google Maps lookup failed: %s", type(e).__name__)
            if real:
                return Found(
                    [], f"I couldn't look up {brief.call} places near {where} just now."
                )
            return Found(
                tests,
                f"I couldn't look up {brief.call} places near {where} just now. "
                "Calling the test numbers.",
            )
        count = f"Found {len(found)} {brief.call} places near {where} on Google Maps."
        if not real:
            # The safety switch: nothing found on the map is ever returned for dialling
            return Found(tests, f"{count} Test mode: calling the test numbers instead.")
        if not found:
            return Found(
                [],
                f"I couldn't find any {brief.call} places with a phone number "
                f"near {where} on Google Maps.",
            )
        return Found(found, count)
