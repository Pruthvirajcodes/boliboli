"""Where a request is, and which language its shops are likely to speak.

A call opens in the city's language (Bengaluru in Kannada, Chennai in Tamil) and
follows the shopkeeper if they answer in another one. Places are read with plain
rules here; with a Sarvam key the master agent reads them and these are the fallback.
"""

import re

from .models import Language

DEFAULT_CITY = "Bengaluru"
DEFAULT_LANGUAGE: Language = "hi"

# The language a shop's phone is most likely answered in, by city
CITY_LANGUAGE: dict[str, Language] = {
    "Bengaluru": "kn",
    "Mysuru": "kn",
    "Mangaluru": "kn",
    "Hubballi": "kn",
    "Chennai": "ta",
    "Coimbatore": "ta",
    "Madurai": "ta",
    "Hyderabad": "te",
    "Visakhapatnam": "te",
    "Vijayawada": "te",
    "Mumbai": "mr",
    "Pune": "mr",
    "Nagpur": "mr",
    "Nashik": "mr",
    "Thane": "mr",
    "Kolkata": "bn",
    "Ahmedabad": "gu",
    "Surat": "gu",
    "Vadodara": "gu",
    "Kochi": "ml",
    "Thiruvananthapuram": "ml",
    "Kozhikode": "ml",
    "Chandigarh": "pa",
    "Amritsar": "pa",
    "Ludhiana": "pa",
    "Bhubaneswar": "od",
    "Delhi": "hi",
    "Noida": "hi",
    "Gurugram": "hi",
    "Ghaziabad": "hi",
    "Jaipur": "hi",
    "Lucknow": "hi",
    "Bhopal": "hi",
    "Indore": "hi",
    "Patna": "hi",
    "Varanasi": "hi",
}

# Other names people use for a city
CITY_ALIASES: dict[str, str] = {
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mysore": "Mysuru",
    "mangalore": "Mangaluru",
    "hubli": "Hubballi",
    "madras": "Chennai",
    "vizag": "Visakhapatnam",
    "secunderabad": "Hyderabad",
    "bombay": "Mumbai",
    "navi mumbai": "Mumbai",
    "poona": "Pune",
    "calcutta": "Kolkata",
    "baroda": "Vadodara",
    "cochin": "Kochi",
    "ernakulam": "Kochi",
    "trivandrum": "Thiruvananthapuram",
    "calicut": "Kozhikode",
    "mohali": "Chandigarh",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "delhi ncr": "Delhi",
    "gurgaon": "Gurugram",
    "banaras": "Varanasi",
}

# Neighbourhoods people name without their city
AREAS: dict[str, str] = {
    "Koramangala": "Bengaluru",
    "HSR Layout": "Bengaluru",
    "Indiranagar": "Bengaluru",
    "BTM Layout": "Bengaluru",
    "Whitefield": "Bengaluru",
    "Jayanagar": "Bengaluru",
    "JP Nagar": "Bengaluru",
    "Marathahalli": "Bengaluru",
    "Bellandur": "Bengaluru",
    "Electronic City": "Bengaluru",
    "Malleshwaram": "Bengaluru",
    "Rajajinagar": "Bengaluru",
    "Hebbal": "Bengaluru",
    "Yelahanka": "Bengaluru",
    "Banashankari": "Bengaluru",
    "SP Road": "Bengaluru",
    "Andheri": "Mumbai",
    "Bandra": "Mumbai",
    "Powai": "Mumbai",
    "Dadar": "Mumbai",
    "Borivali": "Mumbai",
    "Lower Parel": "Mumbai",
    "T Nagar": "Chennai",
    "Adyar": "Chennai",
    "Velachery": "Chennai",
    "Anna Nagar": "Chennai",
    "Gachibowli": "Hyderabad",
    "Madhapur": "Hyderabad",
    "Kondapur": "Hyderabad",
    "Banjara Hills": "Hyderabad",
    "Kukatpally": "Hyderabad",
    "Koregaon Park": "Pune",
    "Hinjewadi": "Pune",
    "Kothrud": "Pune",
    "Baner": "Pune",
    "Viman Nagar": "Pune",
    "Salt Lake": "Kolkata",
    "Park Street": "Kolkata",
    "Connaught Place": "Delhi",
    "Saket": "Delhi",
    "Dwarka": "Delhi",
    "Lajpat Nagar": "Delhi",
    "Karol Bagh": "Delhi",
    "Nehru Place": "Delhi",
    "Satellite": "Ahmedabad",
    "Navrangpura": "Ahmedabad",
    "Kakkanad": "Kochi",
    "Edappally": "Kochi",
}
# Short names people say for an area
AREA_ALIASES: dict[str, str] = {
    "hsr": "HSR Layout",
    "btm": "BTM Layout",
    "indira nagar": "Indiranagar",
    "e city": "Electronic City",
    "ecity": "Electronic City",
    "jp nagar": "JP Nagar",
    "j p nagar": "JP Nagar",
    "t nagar": "T Nagar",
    "t. nagar": "T Nagar",
    "cp": "Connaught Place",
    "kp": "Koregaon Park",
}


def _has(text: str, name: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(name.lower())}(?!\w)", text) is not None


def canonical_city(name: str) -> str:
    """ "bangalore", "Bengaluru, Karnataka" and "BLR" are all Bengaluru."""
    head = name.split(",")[0].strip().lower()
    if head in CITY_ALIASES:
        return CITY_ALIASES[head]
    known = next((c for c in CITY_LANGUAGE if c.lower() == head), None)
    return known or head.title()


def find_city(text: str) -> str | None:
    """The city named in some text, by its own name or another one people use."""
    lower = text.lower()
    return next((c for c in CITY_LANGUAGE if _has(lower, c)), None) or next(
        (c for alias, c in CITY_ALIASES.items() if _has(lower, alias)), None
    )


def find_area(text: str) -> str | None:
    """The neighbourhood named in some text, by full or short name."""
    lower = text.lower()
    return next((a for a in AREAS if _has(lower, a)), None) or next(
        (a for alias, a in AREA_ALIASES.items() if _has(lower, alias)), None
    )


# "in Rajouri Garden", "near MG Road": a capitalised place after a place word
_PLACE = re.compile(
    r"\b(?:in|near|at|around)\s+((?:[A-Z][\w.]*\s?){1,3})(?=$|[\s,.?!])", re.UNICODE
)


def locate(text: str) -> tuple[str, str | None]:
    """(area, city) for a request. The area may be empty; the city is None if we can't tell.

    A known neighbourhood brings its city with it ("HSR" is Bengaluru). An unknown
    place after "in" or "near" is kept as the area, as the customer said it.
    """
    area, city = find_area(text), find_city(text)
    if area:
        return area, city or AREAS[area]
    for match in _PLACE.finditer(text):
        place = match.group(1).strip()
        if canonical_city(place) != city and len(place) > 2:
            return place, city
    return "", city


def language_for(city: str | None) -> Language:
    """The language a call to this city opens in; Hindi where we don't know better."""
    return CITY_LANGUAGE.get(canonical_city(city or ""), DEFAULT_LANGUAGE)
