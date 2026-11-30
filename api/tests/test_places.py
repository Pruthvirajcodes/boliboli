import pytest

from boliboli.models import Language
from boliboli.places import canonical_city, language_for, locate


@pytest.mark.parametrize(
    ("city", "language"),
    [
        ("Bengaluru", "kn"),
        ("bangalore", "kn"),
        ("Chennai", "ta"),
        ("Hyderabad", "te"),
        ("Mumbai", "mr"),
        ("Pune", "mr"),
        ("Kolkata", "bn"),
        ("Ahmedabad", "gu"),
        ("Kochi", "ml"),
        ("Trivandrum", "ml"),
        ("Chandigarh", "pa"),
        ("Amritsar", "pa"),
        ("Bhubaneswar", "od"),
        ("New Delhi", "hi"),
        ("Gurgaon", "hi"),
        ("Jaipur", "hi"),
        ("Lucknow", "hi"),
        ("Shillong", "hi"),  # a city we don't know opens in Hindi
        (None, "hi"),
    ],
)
def test_a_call_opens_in_the_citys_language(
    city: str | None, language: Language
) -> None:
    assert language_for(city) == language


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("single room PG in HSR under 14k", ("HSR Layout", "Bengaluru")),
        ("dolo 650 near indira nagar", ("Indiranagar", "Bengaluru")),
        ("2bhk flat in Andheri under 30k", ("Andheri", "Mumbai")),
        ("AC repair in Gachibowli tomorrow", ("Gachibowli", "Hyderabad")),
        ("maths tuition in Rajouri Garden, Delhi", ("Rajouri Garden", "Delhi")),
        ("plumber in Pune", ("", "Pune")),
        ("iPhone 13 screen repair", ("", None)),  # no place: the master asks
        ("available tablets", ("", None)),  # "available" has no "lab" or place in it
    ],
)
def test_locate(text: str, place: tuple[str, str | None]) -> None:
    assert locate(text) == place


def test_canonical_city() -> None:
    assert canonical_city("Bengaluru, Karnataka") == "Bengaluru"
    assert canonical_city("BLR") == "Bengaluru"
    assert canonical_city("shillong") == "Shillong"
