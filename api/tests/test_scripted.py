"""SIM mode's scripted shops, run fast against a real thread."""

import re

import pytest

from boliboli import scripted
from boliboli.models import (
    Brief,
    CallConnected,
    CallEnded,
    CallLine,
    CallRecord,
    Shop,
)
from boliboli.scripted import SCRIPTS, Scripted
from boliboli.threads import Thread


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scripted, "TIME_SCALE", 0.002)


def brief(scenario: str) -> Brief:
    return Brief(
        title="Dolo 650",
        item="dolo 650",
        call="pharmacy",
        area="Indiranagar",
        city="Bengaluru",
        goal="stock and price",
        scenario=scenario,
    )


def record(shop: Shop, i: int = 0, **more: object) -> CallRecord:
    base = CallRecord(call_id=f"c{i}", shop=shop, turn=1, round=1)
    return base.model_copy(update=more)


@pytest.mark.parametrize(
    ("scenario", "kind"),
    [
        ("rent-pg", "rent"),
        ("med-common", "medicine"),
        ("repair-ac", "general"),
        ("", "general"),
    ],
)
@pytest.mark.anyio
async def test_every_request_gets_two_rounds_of_shops(scenario: str, kind: str) -> None:
    found = await Scripted().find(brief(scenario))
    assert [s.name for s in found.shops] == [s.name for s in SCRIPTS[kind]]
    assert len(found.shops) >= 6 and "(simulated)" in found.note
    assert {s.source for s in found.shops} == {"sim"}
    assert {s.area for s in found.shops} == {"Indiranagar"}


@pytest.mark.parametrize("kind", list(SCRIPTS))
def test_each_script_has_varied_outcomes_and_a_question(kind: str) -> None:
    outcomes = [s.summary.outcome for s in SCRIPTS[kind]]
    assert outcomes[:3].count("answered") >= 1  # the first round brings something back
    assert "needs_info" in outcomes and len(set(outcomes)) >= 4
    asking = next(s for s in SCRIPTS[kind] if s.summary.outcome == "needs_info")
    assert asking.summary.question and asking.callback_summary is not None
    assert asking.callback_summary.outcome == "answered"
    for s in SCRIPTS[kind]:
        assert s.summary.headline and s.summary.chip is not None


@pytest.mark.parametrize("scenario", ["rent-pg", "med-common", "home-plumber"])
@pytest.mark.anyio
async def test_calls_stream_lines_then_end_with_their_summary(scenario: str) -> None:
    sim, b, thread = Scripted(), brief(scenario), Thread()
    for i, shop in enumerate((await sim.find(b)).shops):
        rec = record(shop, i)
        summary = await sim.call(thread, b, rec)
        events = [e for e in thread.events if getattr(e, "call_id", "") == rec.call_id]
        ended = events[-1]
        assert isinstance(ended, CallEnded) and ended.outcome == summary.outcome
        lines = [e for e in events if isinstance(e, CallLine)]
        if summary.outcome in ("no_answer", "busy"):
            assert not lines and ended.seconds is None and ended.reason
            assert not any(isinstance(e, CallConnected) for e in events)
            continue
        assert isinstance(events[0], CallConnected)
        assert [e.n for e in lines] == list(range(len(lines)))
        assert len(rec.lines) == len(lines) and rec.seconds == ended.seconds
        assert lines[0].speaker == "agent" and "recorded" in lines[0].said_en
        assert "Dolo 650" in lines[0].said and "{" not in "".join(e.said for e in lines)
        assert all(e.said and e.said_en for e in lines)
        if shop.language != "en":
            assert any(e.said != e.said_en for e in lines)


@pytest.mark.anyio
async def test_a_shop_that_asked_answers_when_called_back() -> None:
    sim, b, thread = Scripted(), brief("rent-pg"), Thread()
    shop = next(s for s in (await sim.find(b)).shops if s.name == "Sai Comforts PG")
    first = await sim.call(thread, b, record(shop, 1))
    assert first.outcome == "needs_info" and first.question
    promise = thread.events[-3]
    assert isinstance(promise, CallLine) and "call back" in promise.said_en
    again = record(
        shop, 2, callback=True, asked=first.question, tell="It is for a woman."
    )
    second = await sim.call(thread, b, again)
    assert second.outcome == "answered" and second.price is not None
    assert "It is for a woman." in again.lines[0].said


def test_the_agent_never_bargains_or_names_its_own_number() -> None:
    for scripts in SCRIPTS.values():
        for s in scripts:
            for lines in (s.lines, s.callback_lines):
                shop_said = ""
                for line in lines:
                    if line.speaker == "vendor":
                        shop_said += " " + line.said_en.lower()
                        continue
                    en = line.said_en.lower()
                    assert not re.search(
                        r"less|lower|discount|cheaper|reduce|nearby", en
                    )
                    assert "₹" not in en and not re.search(r"\d", en)
                    # any amount it repeats is one the shop said first
                    for word in re.findall(r"\b(\w+ (?:thousand|hundred))\b", en):
                        assert word.split()[0] in shop_said, (s.id, en)


@pytest.mark.anyio
async def test_an_unknown_shop_fails_quietly() -> None:
    thread = Thread()
    stranger = Shop(id="x", name="X", phone="+91", area="A", language="hi")
    summary = await Scripted().call(thread, brief("rent-pg"), record(stranger))
    assert summary.outcome == "failed"
    assert isinstance(thread.events[-1], CallEnded)
