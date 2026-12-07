"""The live dialer with Sarvam, Pipecat and Plivo stubbed out: no keys, no network, no calls."""

import asyncio
from collections.abc import Iterator
from typing import Self, cast

import aiohttp
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from boliboli import phone, sarvam
from boliboli.models import (
    Brief,
    CallConnected,
    CallEnded,
    CallLine,
    CallRecord,
    CallSummary,
    Shop,
    ThreadEvent,
)
from boliboli.settings import settings
from boliboli.threads import Thread

BRIEF = Brief(
    title="Single room PG",
    item="single room pg",
    call="PG",
    city="Bengaluru",
    goal="the monthly rent",
)
SHOP = Shop(
    id="s1", name="PG 1", phone="+910000000001", area="HSR Layout", language="hi"
)
NO_NETWORK = cast(aiohttp.ClientSession, None)


def of[E: ThreadEvent](thread: Thread, kind: type[E]) -> list[E]:
    return [e for e in thread.events if isinstance(e, kind)]


def live_call(thread: Thread) -> phone.LiveCall:
    record = CallRecord(call_id=f"{thread.id}-1", shop=SHOP, turn=1, round=1)
    call = phone.LiveCall(
        record.call_id, thread, BRIEF, record, SHOP, ("नमस्ते", "Hello"), NO_NETWORK
    )
    phone.CALLS[call.call_id] = call
    return call


@pytest.fixture(autouse=True)
def no_calls_left_over() -> Iterator[None]:
    yield
    phone.CALLS.clear()


@pytest.mark.anyio
async def test_a_line_shows_at_once_then_again_in_english(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def english(_session: object, said: str) -> str:
        return "Fourteen thousand"

    monkeypatch.setattr(sarvam, "translate", english)
    thread = Thread()
    call = live_call(thread)
    call.lines.put_nowait(("vendor", "चौदह हज़ार", None))
    call.lines.put_nowait(("agent", "धन्यवाद", "Thank you"))
    call.lines.put_nowait(("vendor", "ok bye", None))  # Latin: nothing to translate
    call.lines.put_nowait(None)
    await asyncio.wait_for(call.listen(), 2)
    assert [(e.n, e.said_en) for e in of(thread, CallLine)] == [
        (0, "चौदह हज़ार"),  # as soon as it's heard
        (0, "Fourteen thousand"),  # the same line, now with its English
        (1, "Thank you"),
        (2, "ok bye"),
    ]
    assert [(line.speaker, line.said_en) for line in call.record.lines] == [
        ("vendor", "Fourteen thousand"),
        ("agent", "Thank you"),
        ("vendor", "ok bye"),
    ]


@pytest.mark.anyio
async def test_sarvam_down_keeps_the_line_and_the_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(*_: object, **__: object) -> str:
        raise sarvam.SarvamBusy("503")

    monkeypatch.setattr(sarvam, "translate", down)
    thread = Thread()
    call = live_call(thread)
    call.lines.put_nowait(("vendor", "चौदह हज़ार", None))
    call.lines.put_nowait(("agent", "धन्यवाद", "Thank you"))
    call.lines.put_nowait(None)
    await asyncio.wait_for(call.listen(), 2)
    assert [e.said_en for e in of(thread, CallLine)] == ["चौदह हज़ार", "Thank you"]


@pytest.mark.parametrize(
    ("cause", "outcome"),
    [
        ("Busy Line", "busy"),
        ("No Answer", "no_answer"),
        ("Ring Timeout Reached", "no_answer"),
        ("Rejected", "no_answer"),
        ("Normal Hangup", "no_answer"),
        ("", "failed"),
        ("Invalid Destination Address", "failed"),
    ],
)
def test_hangup_outcome(cause: str, outcome: str) -> None:
    assert phone.hangup_outcome(cause)[0] == outcome


@pytest.mark.anyio
async def test_a_call_ends_once_with_its_length() -> None:
    thread = Thread()
    call = live_call(thread)
    call.connect()
    assert call.connected_at is not None
    call.connected_at -= 27
    call.recording_url = "/clips/live/x.wav"
    call.finish("answered")
    call.finish("failed", "late")  # ignored
    assert [type(e) for e in thread.events] == [CallConnected, CallEnded]
    ended = of(thread, CallEnded)[0]
    assert (ended.outcome, ended.seconds, ended.recording_url) == (
        "answered",
        27,
        "/clips/live/x.wav",
    )
    assert (call.record.seconds, call.record.recording_url) == (27, "/clips/live/x.wav")


@pytest.mark.anyio
async def test_webhooks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "public_url", "https://boli.example")
    thread = Thread()
    call = live_call(thread)
    app = FastAPI()
    app.include_router(phone.router)
    form = {"content-type": "application/x-www-form-urlencoded"}
    busy = "HangupCauseName=Busy+Line&CallUUID=x"
    with TestClient(app) as client:
        # Without this call's secret, nothing answers: not a guess, not the old URLs
        for path in (
            "/api/telephony/answer/nope/x",
            f"/api/telephony/answer/{call.call_id}/wrong",
            f"/api/telephony/answer/{call.call_id}",
        ):
            assert client.post(path).status_code == 404
        wrong = f"/api/telephony/hangup/{call.call_id}/wrong"
        r = client.post(wrong, content=busy, headers=form)
        assert r.status_code == 404 and of(thread, CallEnded) == []
        with (
            client.websocket_connect(f"/ws/telephony/{call.call_id}/wrong") as ws,
            pytest.raises(WebSocketDisconnect),
        ):
            ws.receive_text()
        assert not call.connected

        xml = client.post(f"/api/telephony/answer/{call.call_id}/{call.nonce}").text
        assert (
            f"wss://boli.example/ws/telephony/{call.call_id}/{call.nonce}" in xml
            and 'bidirectional="true"' in xml
        )
        right = f"/api/telephony/hangup/{call.call_id}/{call.nonce}"
        r = client.post(right, content=busy, headers=form)
        assert r.status_code == 204
        # A call that is over gets a hang-up, never a silent line
        again = client.post(f"/api/telephony/answer/{call.call_id}/{call.nonce}")
        assert "<Hangup/>" in again.text
    assert [(e.outcome, e.reason) for e in of(thread, CallEnded)] == [
        ("busy", "Line busy")
    ]
    assert call.line_outcome == "busy"


@pytest.mark.anyio
async def test_a_busy_line_comes_back_as_a_summary_without_asking_sarvam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def opener(*_: object, **__: object) -> tuple[str, str]:
        return "नमस्ते", "Hello"

    async def place(self: phone.LiveCall) -> None:  # stands in for Plivo: no dialling
        self.hung_up("Busy Line")

    async def never(*_: object, **__: object) -> CallSummary:
        raise AssertionError("nothing was said, so there is nothing to summarise")

    monkeypatch.setattr(sarvam, "make_opener", opener)
    monkeypatch.setattr(phone.LiveCall, "place", place)
    monkeypatch.setattr(sarvam, "summarise", never)
    thread = Thread()
    record = CallRecord(call_id="t-9", shop=SHOP, turn=1, round=1)
    summary = await phone.PhoneDialer().call(thread, BRIEF, record)
    assert (summary.outcome, summary.headline) == ("busy", "Line busy")
    assert [e.outcome for e in of(thread, CallEnded)] == ["busy"]
    assert phone.CALLS == {}


@pytest.mark.anyio
async def test_an_answered_call_is_summarised_from_its_transcript(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def opener(*_: object, **__: object) -> tuple[str, str]:
        return "नमस्ते", "Hello"

    async def place(self: phone.LiveCall) -> None:  # the shop picks up and answers
        self.connect()
        self.say("agent", "नमस्ते", "Hello")
        self.say("vendor", "चौदह हज़ार", "Fourteen thousand")
        self.outcome, self.note = "callback_later", "after 5 pm"
        self.finish("callback_later")

    seen: dict[str, object] = {}

    async def summarise(
        _s: object, _b: object, _shop: object, lines: list, **kw: object
    ):
        seen.update(kw, lines=len(lines))
        return CallSummary(outcome="callback_later", headline="Call back after 5 pm")

    monkeypatch.setattr(sarvam, "make_opener", opener)
    monkeypatch.setattr(phone.LiveCall, "place", place)
    monkeypatch.setattr(sarvam, "summarise", summarise)
    thread = Thread()
    record = CallRecord(call_id="t-3", shop=SHOP, turn=1, round=1)
    summary = await phone.PhoneDialer().call(thread, BRIEF, record)
    assert summary.headline == "Call back after 5 pm"
    assert seen == {"hint": "callback_later", "note": "after 5 pm", "lines": 2}


@pytest.mark.anyio
async def test_the_dialer_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*_: object, **__: object) -> tuple[str, str]:
        raise RuntimeError("opener exploded")

    monkeypatch.setattr(sarvam, "make_opener", boom)
    record = CallRecord(call_id="t-4", shop=SHOP, turn=1, round=1)
    summary = await phone.PhoneDialer().call(Thread(), BRIEF, record)
    assert summary.outcome == "failed"


@pytest.mark.anyio
async def test_a_stopped_call_is_hung_up_before_the_dialer_lets_go(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def opener(*_: object, **__: object) -> tuple[str, str]:
        return "नमस्ते", "Hello"

    async def place(self: phone.LiveCall) -> None:  # ringing, then talking
        self.plivo_uuid = "live-uuid"
        self.connect()

    done: list[str] = []

    async def hang_up_line(self: phone.LiveCall) -> None:
        await asyncio.sleep(0)  # the real one awaits Plivo
        done.append(f"line {self.plivo_uuid}")

    async def stop_pipeline() -> None:
        done.append("pipeline")

    monkeypatch.setattr(sarvam, "make_opener", opener)
    monkeypatch.setattr(phone.LiveCall, "place", place)
    monkeypatch.setattr(phone.LiveCall, "hang_up_line", hang_up_line)
    thread = Thread()
    record = CallRecord(call_id="t-5", shop=SHOP, turn=1, round=1)
    task = asyncio.create_task(phone.PhoneDialer().call(thread, BRIEF, record))
    for _ in range(100):
        if "t-5" in phone.CALLS and phone.CALLS["t-5"].connected:
            break
        await asyncio.sleep(0.005)
    phone.CALLS["t-5"].stop = stop_pipeline
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert done == ["pipeline", "line live-uuid"]
    assert [(e.outcome, e.reason) for e in of(thread, CallEnded)] == [
        ("failed", "Stopped")
    ]
    assert phone.CALLS == {}


@pytest.mark.anyio
async def test_shutdown_hangs_up_every_open_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hung: list[str] = []

    async def hang_up_line(self: phone.LiveCall) -> None:
        hung.append(self.call_id)

    monkeypatch.setattr(phone.LiveCall, "hang_up_line", hang_up_line)
    thread = Thread()
    open_call = live_call(thread)
    open_call.connect()
    over = live_call(Thread())
    over.call_id = "over"
    phone.CALLS["over"] = over
    over.finish("answered")
    await phone.hang_up_all()
    assert hung == [open_call.call_id]
    assert [(e.outcome, e.reason) for e in of(thread, CallEnded)] == [
        ("failed", "Stopped")
    ]
    await phone.hang_up_all()  # nothing open now
    assert hung == [open_call.call_id]


class Reply:
    def __init__(self, status: int, body: object) -> None:
        self.status, self.body = status, body

    async def json(self, content_type: str | None = None) -> object:
        return self.body

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


class Plivo:
    """Stands in for Plivo's API: remembers what was asked of it. No calls are placed."""

    def __init__(self, reply: object) -> None:
        self.reply = reply
        self.posted: list[str] = []
        self.deleted: list[str] = []

    def post(self, url: str, **_: object) -> Reply:
        self.posted.append(url)
        return Reply(201, self.reply)

    def delete(self, url: str, **_: object) -> Reply:
        self.deleted.append(url)
        return Reply(204, None)


@pytest.mark.anyio
async def test_a_call_that_is_still_ringing_can_be_cancelled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "plivo_auth_id", "ACCT")
    monkeypatch.setattr(settings, "public_url", "https://boli.example")
    monkeypatch.setattr(phone, "NO_ANSWER_AFTER", 60)
    plivo = Plivo({"message": "call fired", "request_uuid": "req-1", "api_id": "x"})
    call = live_call(Thread())
    call.session = cast(aiohttp.ClientSession, plivo)
    await call.place()
    assert call.request_uuid == "req-1" and call.plivo_uuid is None
    assert len(call.nonce) >= 16 and call.nonce != live_call(Thread()).nonce

    await call.hang_up_line()  # nobody has picked up: cancel the request
    assert plivo.deleted == ["https://api.plivo.com/v1/Account/ACCT/Request/req-1/"]

    call.plivo_uuid = "call-9"  # once it is answered, the call itself is hung up
    await call.hang_up_line()
    assert plivo.deleted[-1] == "https://api.plivo.com/v1/Account/ACCT/Call/call-9/"
    call.finish("failed")


@pytest.mark.anyio
@pytest.mark.parametrize("reply", [{"request_uuid": ["req-7"]}, {}, "not json", None])
async def test_plivos_reply_is_read_carefully(
    monkeypatch: pytest.MonkeyPatch, reply: object
) -> None:
    monkeypatch.setattr(phone, "NO_ANSWER_AFTER", 60)
    plivo = Plivo(reply)
    call = live_call(Thread())
    call.session = cast(aiohttp.ClientSession, plivo)
    await call.place()
    assert call.request_uuid == ("req-7" if isinstance(reply, dict) and reply else None)
    await call.hang_up_line()
    assert len(plivo.deleted) == (1 if call.request_uuid else 0)
    call.finish("failed")


@pytest.mark.anyio
async def test_a_call_nobody_answers_stops_ringing_when_we_give_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def opener(*_: object, **__: object) -> tuple[str, str]:
        return "नमस्ते", "Hello"

    plivo = Plivo({"request_uuid": "req-2"})
    real_place = phone.LiveCall.place

    async def place(self: phone.LiveCall) -> None:
        self.session = cast(aiohttp.ClientSession, plivo)
        await real_place(self)

    monkeypatch.setattr(sarvam, "make_opener", opener)
    monkeypatch.setattr(phone.LiveCall, "place", place)
    monkeypatch.setattr(phone, "NO_ANSWER_AFTER", 0.01)  # our own no-answer timer
    record = CallRecord(call_id="t-6", shop=SHOP, turn=1, round=1)
    summary = await phone.PhoneDialer().call(Thread(), BRIEF, record)
    assert summary.outcome == "no_answer"
    assert plivo.deleted == [
        f"https://api.plivo.com/v1/Account/{settings.plivo_auth_id}/Request/req-2/"
    ]


def test_the_audio_stream_keeps_the_public_urls_sub_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "public_url", "https://example.com/boliboli/")
    call = live_call(Thread())
    xml = phone.answer_xml(call)
    assert (
        f"wss://example.com/boliboli/ws/telephony/{call.call_id}/{call.nonce}<" in xml
    )
