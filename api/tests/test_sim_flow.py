"""The whole SIM demo over the real HTTP and WebSocket routes, sped up."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from boliboli import main, sim
from boliboli.settings import settings

ASK = "single room PG available in Koramangala under 14k with power backup"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(sim, "TIME_SCALE", 0.05)
    with TestClient(main.app) as c:  # startup resets the SIM data
        yield c


def search(client: TestClient, text: str = ASK) -> list[dict[str, Any]]:
    intent = client.post("/api/intent", json={"text": text}).json()
    search_id = client.post("/api/searches", json={"intent": intent}).json()[
        "search_id"
    ]
    events = []
    with client.websocket_connect(f"/ws/searches/{search_id}") as ws:
        while not events or events[-1]["type"] != "done":
            events.append(ws.receive_json())
    return events


def of(events: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == kind]


def test_first_search_calls_shops_and_negotiates(client: TestClient) -> None:
    events = search(client)
    assert [e["fact"]["shop"]["name"] for e in of(events, "index_hit")] == [
        "Sai Comforts PG"
    ]
    assert len(of(events, "call_started")) == 4
    assert [e["status"] for e in of(events, "call_ended")].count("switched_off") == 1

    drop = next(e for e in of(events, "quote") if e["previous"])
    assert drop["fact"]["shop"]["name"] == "Comfort Stay PG"
    assert (drop["previous"], drop["fact"]["amount"]) == (13500, 12500)
    # First the cheapest quote (13,000) anchors Comfort Stay; its drop to 12,500 then anchors the rest.
    assert [(e["anchor"], e["ask"]) for e in of(events, "anchor")] == [
        (13000, 12500),
        (12500, 12000),
        (12500, 12000),
    ]
    assert events[-1] == {"type": "done", "best_call_id": drop["call_id"]}

    # Every quote is spoken first: its vendor line comes before it on the same call.
    for quote in of(events, "quote"):
        i = events.index(quote)
        assert (
            events[i - 1]["type"] == "line"
            and events[i - 1]["call_id"] == quote["call_id"]
        )


def test_second_search_is_answered_from_the_index(client: TestClient) -> None:
    search(client)
    again = search(client)
    assert of(again, "call_started") == []
    assert sorted(e["fact"]["amount"] for e in of(again, "index_hit")) == [
        12500,
        13000,
        13800,
        14000,
    ]


def test_any_area_works_but_only_pgs_are_scripted(client: TestClient) -> None:
    hsr = search(client, "PG in HSR Layout under 14k")
    assert {e["shop"]["area"] for e in of(hsr, "call_started")} == {"HSR Layout"}
    medicine = search(client, "dolo 650 tablets in Indiranagar")
    assert [e["type"] for e in medicine] == ["done"]


def test_asking_twice_at_once_joins_one_search(client: TestClient) -> None:
    intent = client.post("/api/intent", json={"text": ASK}).json()
    first = client.post("/api/searches", json={"intent": intent}).json()["search_id"]
    second = client.post("/api/searches", json={"intent": intent}).json()["search_id"]
    assert first == second
    with client.websocket_connect(f"/ws/searches/{first}") as ws:
        while ws.receive_json()["type"] != "done":
            pass


def test_unknown_search_closes_with_4404(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        client.websocket_connect("/ws/searches/nope") as ws,
    ):
        ws.receive_json()
    assert closed.value.code == 4404


def test_a_crashing_search_still_ends(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*_: object) -> None:
        raise RuntimeError("shop exploded")

    monkeypatch.setattr(sim, "run_search", boom)
    assert search(client) == [{"type": "done", "best_call_id": None}]


def test_live_mode_refuses_to_start_without_keys(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "mode", "live")
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    intent = client.post("/api/intent", json={"text": ASK}).json()
    r = client.post("/api/searches", json={"intent": intent})
    assert r.status_code == 503 and "SARVAM_API_KEY" in r.json()["detail"]
    assert client.post("/api/sim/reset").status_code == 403


def test_clips_are_served(client: TestClient) -> None:
    r = client.get("/clips/kn-quote.m4a")
    assert r.status_code == 200 and len(r.content) > 1000
