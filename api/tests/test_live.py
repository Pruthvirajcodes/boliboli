"""Live-mode logic with Sarvam and Pipecat stubbed out: no keys, no network, no calls."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import aiohttp
import pytest
from fastapi.testclient import TestClient

from boliboli import live, main, sarvam
from boliboli.coordinator import Search
from boliboli.models import (
    AnchorUsed,
    CallEnded,
    CallLine,
    Event,
    Intent,
    QuoteHeard,
    Shop,
)
from boliboli.sarvam import Heard, parse_heard, rupees
from boliboli.settings import settings
from boliboli.store import Store

INTENT = Intent(text="single room PG", category="pg", area="Koramangala", budget=14000)


# ---- reading the model's reply ---------------------------------------------------


@pytest.mark.parametrize(
    ("value", "amount"),
    [
        (13500, 13500),
        (13500.0, 13500),
        ("13,500", 13500),
        ("₹13500", 13500),
        ("chaudah", None),
        (True, None),
        (-5, None),
    ],
)
def test_rupees(value: Any, amount: int | None) -> None:
    assert rupees(value) == amount


def test_parse_heard_keeps_good_costs_and_drops_garbled_ones() -> None:
    reply = 'Sure! {"en": "14k, deposit 2 months", "amount": "14,000", "costs": [{"label": "deposit", "amount": 28000, "note": "2 months"}, {"label": "food", "amount": "ask"}]}'
    heard = parse_heard(reply, "चौदह हज़ार")
    assert heard.amount == 14000
    assert [(c.label, c.amount) for c in heard.costs] == [("Deposit", 28000)]


@pytest.mark.parametrize(
    "reply", ["no json here", '{"en": 5, "amount": {}}', '{"amount": 0}', "{not json}"]
)
def test_parse_heard_never_invents_a_price(reply: str) -> None:
    heard = parse_heard(reply, "हाँ जी")
    assert heard.amount is None and heard.en


# ---- calls ------------------------------------------------------------------------


def of[E: Event](search: Search, kind: type[E]) -> list[E]:
    return [e for e in search.events if isinstance(e, kind)]


def shop(i: int) -> Shop:
    return Shop(
        id=f"s{i}", name=f"PG {i}", phone=f"+91{i}", area="Koramangala", language="hi"
    )


def call(search: Search, i: int, nudges: list[str]) -> live.LiveCall:
    no_network = cast(
        aiohttp.ClientSession, None
    )  # record() and anchoring never touch it
    c = live.LiveCall(
        f"{search.id}-{i}", search, Store(), shop(i), ("नमस्ते", "Hello"), no_network
    )

    async def nudge(note: str) -> None:
        nudges.append(note)

    c.nudge = nudge
    c.connected = True
    live.CALLS[c.call_id] = c
    return c


@pytest.fixture
def clips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    (tmp_path / "clips").mkdir()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    yield tmp_path / "clips"
    live.CALLS.clear()


@pytest.mark.anyio
async def test_a_cheaper_quote_anchors_the_other_call(clips: Path) -> None:
    search, nudges = Search(INTENT), []
    a, b = call(search, 1, nudges), call(search, 2, nudges)
    await a.record(Heard(en="14k", amount=14000), "चौदह हज़ार", b"\0\0" * 800)
    await b.record(Heard(en="13k", amount=13000), "तेरह हज़ार", b"\0\0" * 800)
    assert len(nudges) == 1 and "₹13,000" in nudges[0] and "₹12,500" in nudges[0]
    anchors = of(search, AnchorUsed)
    assert [(e.call_id, e.anchor, e.ask) for e in anchors] == [
        (a.call_id, 13000, 12500)
    ]

    await b.record(
        Heard(en="13k", amount=13000), "तेरह हज़ार", b""
    )  # same best: no second nudge
    await a.record(Heard(en="13.5k", amount=13500), "साढ़े तेरह", b"\0\0" * 800)
    drop = of(search, QuoteHeard)[-1]
    assert (drop.previous, drop.fact.amount) == (14000, 13500)
    assert sorted(p.name for p in clips.iterdir()) == [
        f"{a.call_id}-1.wav",
        f"{a.call_id}-2.wav",
        f"{b.call_id}-1.wav",
    ]


@pytest.mark.anyio
async def test_new_costs_update_the_quote_without_a_new_clip(clips: Path) -> None:
    search = Search(INTENT)
    a = call(search, 1, [])
    await a.record(Heard(en="14k", amount=14000), "चौदह हज़ार", b"\0\0")
    await a.record(
        Heard(en="deposit 2 months", costs=[{"label": "deposit", "amount": 28000}]),
        "डिपॉज़िट",
        b"",
    )
    quotes = of(search, QuoteHeard)
    assert [q.fact.costs[0].amount for q in quotes[1:]] == [28000]
    assert quotes[1].fact.clip_url == quotes[0].fact.clip_url
    assert len(list(clips.iterdir())) == 1


@pytest.mark.anyio
async def test_sarvam_down_shows_the_line_untranslated(
    clips: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(*_: object, **__: object) -> Heard:
        raise sarvam.SarvamBusy("503")

    monkeypatch.setattr(sarvam, "hear", down)
    search = Search(INTENT)
    a = call(search, 1, [])
    a.lines.put_nowait(("vendor", "चौदह हज़ार", b""))
    a.lines.put_nowait(("agent", "धन्यवाद", "Thank you"))
    a.lines.put_nowait(None)
    await asyncio.wait_for(a.listen(), 2)
    assert [(e.speaker, e.said_en) for e in of(search, CallLine)] == [
        ("vendor", "चौदह हज़ार"),
        ("agent", "Thank you"),
    ]


@pytest.mark.anyio
async def test_a_line_shows_at_once_then_again_in_english(
    clips: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def heard(*_: object, **__: object) -> Heard:
        return Heard(en="Fourteen thousand")

    monkeypatch.setattr(sarvam, "hear", heard)
    search = Search(INTENT)
    a = call(search, 1, [])
    a.lines.put_nowait(("vendor", "चौदह हज़ार", b""))
    a.lines.put_nowait(("agent", "धन्यवाद", "Thank you"))
    a.lines.put_nowait(None)
    await asyncio.wait_for(a.listen(), 2)
    assert [(e.n, e.said_en) for e in of(search, CallLine)] == [
        (0, "चौदह हज़ार"),  # as soon as it's heard
        (0, "Fourteen thousand"),  # the same line, now with its English
        (1, "Thank you"),
    ]


@pytest.mark.parametrize(
    ("cause", "status"),
    [
        ("Busy Line", "busy"),
        ("No Answer", "switched_off"),
        ("Ring Timeout Reached", "switched_off"),
        ("Normal Hangup", "done"),
        ("", "switched_off"),
    ],
)
def test_hangup_reason(cause: str, status: str) -> None:
    assert live.hangup_reason(cause)[0] == status


def test_test_shops_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "test_shops",
        "+919800000001:kn:Sri Lakshmi PG, +919800000002::,"
        "+919800000003:hi:Apollo: Main Road:medicine,+919800000004:hi:Green Nest:pg",
    )
    intent = Intent(text="pg", category="pg", area="HSR Layout")
    assert [(s.id, s.name, s.language, s.area) for s in live.test_shops(intent)] == [
        ("test-0001", "Sri Lakshmi PG", "kn", "HSR Layout"),  # untagged: every search
        ("test-0002", "Shop 0002", "hi", "HSR Layout"),
        ("test-0004", "Green Nest", "hi", "HSR Layout"),  # tagged pg
    ]
    medicine = intent.model_copy(update={"category": "medicine"})
    assert [s.name for s in live.test_shops(medicine)][-1] == "Apollo: Main Road"


def test_a_search_rings_at_most_five_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "test_shops",
        ",".join(f"+9198000000{i:02}:hi:Shop {i}" for i in range(8)),
    )
    intent = Intent(text="pg", category="pg", area="HSR Layout")
    assert len(live.test_shops(intent)) == live.MAX_CALLS == 5


# ---- Plivo webhooks ------------------------------------------------------------------


@pytest.mark.anyio
async def test_webhooks(clips: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "public_url", "https://boli.example")
    search = Search(INTENT)
    c = call(search, 1, [])
    c.connected = False
    with TestClient(main.app) as client:
        assert "<Hangup/>" in client.post("/api/telephony/answer/nope").text
        xml = client.post(f"/api/telephony/answer/{c.call_id}").text
        assert (
            f"wss://boli.example/ws/telephony/{c.call_id}" in xml
            and 'bidirectional="true"' in xml
        )
        r = client.post(
            f"/api/telephony/hangup/{c.call_id}",
            content="HangupCauseName=Busy+Line&CallUUID=x",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        assert r.status_code == 204
    ended = of(search, CallEnded)
    assert [(e.status, e.reason) for e in ended] == [
        ("busy", "Line busy. Not retrying.")
    ]


def test_parse_heard_keeps_the_price_when_the_translation_is_missing() -> None:
    heard = parse_heard('{"en": null, "amount": 14000}', "चौदह हज़ार")
    assert (heard.en, heard.amount) == ("चौदह हज़ार", 14000)


@pytest.mark.anyio
async def test_an_unexpected_failure_keeps_the_line_and_the_call(
    clips: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: object, **__: object) -> Heard:
        raise KeyError("choices")

    monkeypatch.setattr(sarvam, "hear", broken)
    search = Search(INTENT)
    a = call(search, 1, [])
    a.lines.put_nowait(("vendor", "चौदह हज़ार", b""))
    a.lines.put_nowait(("agent", "धन्यवाद", "Thank you"))
    a.lines.put_nowait(None)
    await asyncio.wait_for(a.listen(), 2)
    # The shop's line still shows, untranslated, and the call carries on
    assert [e.said_en for e in of(search, CallLine)] == ["चौदह हज़ार", "Thank you"]
