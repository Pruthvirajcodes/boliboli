"""The HTTP and WebSocket routes around a thread, with the master agent, the shops
and the phone all faked: no keys, no network, no calls."""

import asyncio
import time
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from boliboli import human, main, master, threads
from boliboli.limits import TokenBuckets
from boliboli.models import (
    Answer,
    Brief,
    CachedResult,
    CallConnected,
    CallEnded,
    CallLine,
    CallRecord,
    CallSummary,
    Shop,
    TranscriptLine,
)
from boliboli.settings import settings
from boliboli.store import Store
from boliboli.threads import Found, Runner, Thread

ASK = "dolo 650 in Indiranagar"
BRIEF = Brief(
    title="Dolo 650",
    item="dolo 650",
    call="pharmacy",
    area="Indiranagar",
    city="Bengaluru",
    goal="in stock, and the price per strip",
    emphasis=["dolo 650", "Indiranagar"],
)


class Shops:
    async def find(self, brief: Brief, real: bool | None = None) -> Found:
        shops = [
            Shop(
                id=f"s{i}",
                name=f"Pharmacy {i}",
                phone=f"+9198000000{i:02}",
                area=brief.area,
                language="kn",
                source="maps",
            )
            for i in range(4)
        ]
        return Found(shops, "Found 4 pharmacy places near Indiranagar on Google Maps.")


class Phone:
    """Every shop picks up, says one line and answers. `hold` keeps calls open."""

    def __init__(self) -> None:
        self.hold: asyncio.Event | None = None

    async def call(
        self, thread: Thread, brief: Brief, record: CallRecord
    ) -> CallSummary:
        thread.emit(CallConnected(call_id=record.call_id))
        said = ("vendor", "ಇದೆ, ಮೂವತ್ತು ರೂಪಾಯಿ.", "Yes, thirty rupees.")
        record.lines.append(
            TranscriptLine(speaker="vendor", said=said[1], said_en=said[2])
        )
        thread.emit(
            CallLine(
                call_id=record.call_id,
                speaker="vendor",
                said=said[1],
                said_en=said[2],
                n=0,
            )
        )
        if self.hold:
            await self.hold.wait()
        thread.emit(CallEnded(call_id=record.call_id, outcome="answered", seconds=9))
        return CallSummary(outcome="answered", headline="In stock, ₹30 a strip")


class Master:
    """Asks one question first, then phones shops for two rounds and answers."""

    async def read(self, _s: Any, ctx: master.Context, text: str) -> master.Read:
        if not ctx.said:
            return master.Read(
                action="ask", say="Before I call:", questions=["How many strips?"]
            )
        return master.Read(action="call", brief=BRIEF, more="other shops" in text)

    async def decide(
        self, _s: Any, _b: Brief, _r: list[CallRecord], round_no: int, _left: int
    ) -> master.Decision:
        return master.Decision(finish=round_no >= 2, thinking="Trying more.")

    async def answer(
        self,
        _s: Any,
        _b: Brief,
        turn: int,
        records: list[CallRecord],
        _cached: list[CachedResult],
    ) -> Answer:
        return Answer(turn=turn, lead=f"{len(records)} shops answered.")


@pytest.fixture
def phone() -> Phone:
    return Phone()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, phone: Phone) -> Iterator[TestClient]:
    """The app with every key "set" and nothing real behind it."""
    for key in (
        "sarvam_api_key",
        "plivo_auth_id",
        "plivo_auth_token",
        "plivo_from_number",
        "public_url",
        "test_shops",
    ):
        monkeypatch.setattr(settings, key, "x")
    monkeypatch.setattr(settings, "calls_per_round", 2)
    monkeypatch.setattr(settings, "max_running_turns", 2)
    monkeypatch.setattr(main, "new_chats", TokenBuckets(capacity=5, refill_seconds=120))
    fake = Master()
    for name in ("read", "decide", "answer"):
        monkeypatch.setattr(threads.master, name, getattr(fake, name))
    store = Store(ask_cooldown=timedelta(hours=24))
    monkeypatch.setattr(main, "runner", Runner(store, Shops(), phone))
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def no_keys(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for key in ("sarvam_api_key", "plivo_auth_id", "test_shops", "apify_token"):
        monkeypatch.setattr(settings, key, "")
    with TestClient(main.app) as c:
        yield c


def until_done(ws: Any, turn: int) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while not events or events[-1] != {**events[-1], "type": "done", "turn": turn}:
        events.append(ws.receive_json())
    return events


def of(events: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == kind]


def test_a_request_is_asked_about_called_in_rounds_and_answered(
    client: TestClient,
) -> None:
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        first = until_done(ws, 1)
        assert first[0] == {"type": "user", "turn": 1, "text": ASK}
        question = of(first, "master")[-1]
        assert question["kind"] == "question" and question["questions"]
        assert first[-1]["waiting"] and of(first, "call_started") == []

        r = client.post(f"/api/threads/{thread_id}/messages", json={"text": "two"})
        assert r.json() == {"ok": True}
        second = until_done(ws, 2)

    assert of(second, "understood")[0]["emphasis"] == ["dolo 650", "Indiranagar"]
    assert [e["calls"] for e in of(second, "round_started")] == [2, 2]
    started = of(second, "call_started")
    assert len(started) == 4 and all(e["turn"] == 2 for e in started)
    assert any(e["kind"] == "thinking" for e in of(second, "master"))
    # Every call ends and collapses into a summary; lines carry their place
    ids = {e["call_id"] for e in started}
    assert {e["call_id"] for e in of(second, "call_ended")} == ids
    assert {e["call_id"] for e in of(second, "call_summary")} == ids
    assert all(e["n"] == 0 for e in of(second, "line"))
    assert of(second, "answer")[-1]["lead"] == "4 shops answered."
    assert second[-1] == {"type": "done", "turn": 2, "waiting": False}

    # Anyone who connects later gets the whole thread again
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        replay = [ws.receive_json() for _ in range(len(first) + len(second))]
    assert replay == first + second


def test_the_thread_continues_and_runs_out_of_shops_honestly(
    client: TestClient,
) -> None:
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        client.post(f"/api/threads/{thread_id}/messages", json={"text": "two"})
        until_done(ws, 2)
        said = {"text": "not happy, try other shops"}
        client.post(f"/api/threads/{thread_id}/messages", json=said)
        third = until_done(ws, 3)
    assert of(third, "call_started") == []  # all four were phoned already
    assert "every shop" in of(third, "master")[-1]["text"]


def test_unknown_threads_and_empty_messages(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        client.websocket_connect("/ws/threads/nope") as ws,
    ):
        ws.receive_json()
    assert closed.value.code == 4404
    assert (
        client.post("/api/threads/nope/messages", json={"text": "hi"}).status_code
        == 404
    )
    assert client.post("/api/threads", json={"text": "  "}).status_code == 400


def test_a_message_is_refused_while_the_last_one_is_being_worked_on(
    client: TestClient, phone: Phone
) -> None:
    phone.hold = asyncio.Event()  # the calls stay open
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        url = f"/api/threads/{thread_id}/messages"
        assert client.post(url, json={"text": "two"}).status_code == 200
        assert client.post(url, json={"text": "hello?"}).status_code == 409


def test_without_keys_the_app_starts_and_refuses_requests_clearly(
    no_keys: TestClient,
) -> None:
    health = no_keys.get("/api/health").json()
    assert health["ok"] and not health["ready"]
    assert "SARVAM_API_KEY" in health["missing_keys"]
    assert not health["dial_real_shops"]

    r = no_keys.post("/api/threads", json={"text": ASK})
    assert r.status_code == 503 and r.json() == {"detail": "API keys not set"}
    assert main.runner.threads == {}  # nothing was started, nothing is faked
    assert no_keys.post("/api/sim/reset").status_code == 404  # SIM mode is gone


def test_a_thread_started_with_keys_refuses_messages_once_they_are_gone(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    r = client.post(f"/api/threads/{thread_id}/messages", json={"text": "two"})
    assert r.status_code == 503 and r.json()["detail"] == "API keys not set"


def test_stop_ends_the_running_turn(client: TestClient, phone: Phone) -> None:
    phone.hold = asyncio.Event()
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        client.post(f"/api/threads/{thread_id}/messages", json={"text": "two"})
        while ws.receive_json()["type"] != "call_connected":
            pass
        assert client.post(f"/api/threads/{thread_id}/stop").json() == {"ok": True}
        rest = until_done(ws, 2)
    assert of(rest, "master")[-1]["text"].startswith("Stopped.")
    assert of(rest, "answer") == []
    assert client.post("/api/threads/nope/stop").status_code == 404
    assert client.post(f"/api/threads/{thread_id}/stop").status_code == 200  # no-op


def test_when_every_line_is_busy_a_new_request_is_turned_away_kindly(
    client: TestClient, phone: Phone
) -> None:
    phone.hold = asyncio.Event()
    ids = [
        client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
        for _ in "ab"
    ]
    for thread_id in ids:  # answer the question, so both are on the phone
        with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
            until_done(ws, 1)
            client.post(f"/api/threads/{thread_id}/messages", json={"text": "two"})
            while ws.receive_json()["type"] != "call_connected":
                pass
    r = client.post("/api/threads", json={"text": ASK})
    assert r.status_code == 429 and "Try again in a minute" in r.json()["detail"]
    assert len(main.runner.threads) == 2


def test_one_visitor_cannot_start_chat_after_chat(client: TestClient) -> None:
    def ask(address: str) -> int:
        headers = {"x-forwarded-for": address}
        r = client.post("/api/threads", json={"text": ASK}, headers=headers)
        if r.status_code == 200:  # let its first turn (a question) finish
            with client.websocket_connect(f"/ws/threads/{r.json()['thread_id']}") as ws:
                until_done(ws, 1)
        return r.status_code

    assert [ask("203.0.113.9") for _ in range(6)] == [200] * 5 + [429]
    assert ask("198.51.100.4") == 200  # another visitor is not affected
    r = client.post(
        "/api/threads", json={"text": ASK}, headers={"x-forwarded-for": "203.0.113.9"}
    )
    assert "few minutes" in r.json()["detail"]


def test_real_calls_need_the_switch_and_a_few_seconds_on_the_page(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = {"text": ASK, "real": True}
    r = client.post("/api/threads", json=real)
    assert r.status_code == 403 and "switched off" in r.json()["detail"]

    monkeypatch.setattr(settings, "allow_real_calls", True)
    monkeypatch.setattr(settings, "apify_token", "x")
    health = client.get("/api/health").json()
    assert health["real_calls"] and health["test_numbers"] == 1
    fresh = client.get("/api/ticket").json()["ticket"]
    for ticket in ("", fresh):  # no ticket, or one fetched just now
        r = client.post("/api/threads", json={**real, "ticket": ticket})
        assert r.status_code == 403 and "few seconds" in r.json()["detail"]
    assert main.runner.threads == {}

    aged = human.issue(now=time.time() - 6)
    thread_id = client.post("/api/threads", json={**real, "ticket": aged}).json()[
        "thread_id"
    ]
    assert main.runner.threads[thread_id].real
    test_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    assert not main.runner.threads[test_id].real
