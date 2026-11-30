"""The whole SIM demo over the real HTTP and WebSocket routes, sped up."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from boliboli import main, scripted

ASK = "single room PG in Koramangala under 14k"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(scripted, "TIME_SCALE", 0.02)
    with TestClient(main.app) as c:  # startup resets the SIM data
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
        assert question["kind"] == "question" and 1 <= len(question["questions"]) <= 3
        assert first[-1]["waiting"] and of(first, "call_started") == []

        said = {"text": "with food, for a working man, moving in next week"}
        r = client.post(f"/api/threads/{thread_id}/messages", json=said)
        assert r.json() == {"ok": True}
        second = until_done(ws, 2)

    assert len(of(second, "round_started")) >= 2
    started = of(second, "call_started")
    assert len(started) >= 4 and all(e["turn"] == 2 for e in started)
    assert any(e["kind"] == "thinking" for e in of(second, "master"))
    # Every call ends and collapses into a summary; lines carry their place
    ids = {e["call_id"] for e in started}
    assert {e["call_id"] for e in of(second, "call_ended")} == ids
    assert {e["call_id"] for e in of(second, "call_summary")} == ids
    assert of(second, "line") and all(e["n"] is not None for e in of(second, "line"))
    assert len({e["outcome"] for e in of(second, "call_ended")}) >= 2
    answer = of(second, "answer")[-1]
    assert answer["lead"] and answer["items"]
    assert {i["ref"] for i in answer["items"]} <= ids
    assert second[-1]["waiting"] in (True, False)

    # Anyone who connects later gets the whole thread again
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        replay = [ws.receive_json() for _ in range(len(first) + len(second))]
    assert replay == first + second


def test_just_call_skips_the_questions(client: TestClient) -> None:
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        client.post(f"/api/threads/{thread_id}/messages", json={"text": "just call"})
        events = until_done(ws, 2)
    assert of(events, "call_started") and of(events, "answer")


def test_the_thread_continues_with_try_other_shops(client: TestClient) -> None:
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        client.post(f"/api/threads/{thread_id}/messages", json={"text": "just call"})
        before = {e["shop"]["id"] for e in of(until_done(ws, 2), "call_started")}
        client.post(
            f"/api/threads/{thread_id}/messages",
            json={"text": "not happy, try other shops"},
        )
        third = until_done(ws, 3)
    assert third[-1] == {"type": "done", "turn": 3, "waiting": third[-1]["waiting"]}
    again = {e["shop"]["id"] for e in of(third, "call_started")}
    assert not (again & before) or not again  # new shops, or an honest "none left"
    assert of(third, "answer") or of(third, "master")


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
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scripted, "TIME_SCALE", 1.0)
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        url = f"/api/threads/{thread_id}/messages"
        assert client.post(url, json={"text": "just call"}).status_code == 200
        assert client.post(url, json={"text": "hello?"}).status_code == 409


def test_health_says_calls_are_simulated_and_clips_are_served(
    client: TestClient,
) -> None:
    health = client.get("/api/health").json()
    assert health["simulated"] and health["mode"] == "sim"
    assert not health["dial_real_shops"]
    assert client.post("/api/sim/reset").status_code == 200
    r = client.get("/clips/kn-quote.m4a")
    assert r.status_code == 200 and len(r.content) > 1000


def test_answering_a_shops_question_calls_that_shop_back(client: TestClient) -> None:
    thread_id = client.post("/api/threads", json={"text": ASK}).json()["thread_id"]
    with client.websocket_connect(f"/ws/threads/{thread_id}") as ws:
        until_done(ws, 1)
        said = {"text": "with food, for a working man, moving in next week"}
        client.post(f"/api/threads/{thread_id}/messages", json=said)
        second = until_done(ws, 2)
        asked = [
            e
            for e in of(second, "call_summary")
            if e["summary"]["outcome"] == "needs_info"
        ]
        assert (
            asked and second[-1]["waiting"]
        )  # the shop's question is put to the customer
        assert asked[0]["summary"]["question"] in (
            of(second, "answer")[-1]["note"] or ""
        )

        client.post(f"/api/threads/{thread_id}/messages", json={"text": "six months"})
        third = until_done(ws, 3)
    stuck = next(
        e for e in of(second, "call_started") if e["call_id"] == asked[0]["call_id"]
    )
    back = of(third, "call_started")
    assert [(e["shop"]["id"], e["callback"]) for e in back] == [
        (stuck["shop"]["id"], True)
    ]
    assert of(third, "call_summary")[-1]["summary"]["outcome"] == "answered"
