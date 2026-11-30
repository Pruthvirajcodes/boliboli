"""The agent waits out a shopkeeper's short pause instead of answering each half."""

import asyncio

import pytest
from pipecat.clocks.system_clock import SystemClock
from pipecat.frames.frames import (
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
)
from pipecat.processors.frame_processor import FrameProcessorSetup
from pipecat.utils.asyncio.task_manager import TaskManager

from boliboli import pipeline

pytestmark = pytest.mark.anyio


async def started_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[pipeline.HoldingTurnStop, list]:
    monkeypatch.setattr(pipeline, "TURN_HOLD", 0.05)
    stop = pipeline.HoldingTurnStop()
    await stop.setup(
        FrameProcessorSetup(
            clock=SystemClock(),
            task_manager=TaskManager(loop=asyncio.get_running_loop()),
            pipeline_worker=None,  # type: ignore  # a strategy only needs tasks
        )
    )
    ended: list = []

    @stop.event_handler("on_user_turn_stopped")
    async def _ended(*_args) -> None:
        ended.append(True)

    await stop.handle_user_turn_started()
    return stop, ended


async def say(stop: pipeline.HoldingTurnStop, text: str) -> None:
    await stop.process_frame(ProposedUserStartedSpeakingFrame())
    await stop.process_frame(TranscriptionFrame(text, "shop", "now", finalized=True))
    await stop.process_frame(ProposedUserStoppedSpeakingFrame())


async def test_turn_ends_after_the_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    stop, ended = await started_turn(monkeypatch)
    await say(stop, "das hazaar")
    assert ended == []  # not straight away
    await asyncio.sleep(0.1)
    assert ended == [True]
    await stop.cleanup()


async def test_speaking_again_keeps_the_turn_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop, ended = await started_turn(monkeypatch)
    await say(stop, "das hazaar")
    await asyncio.sleep(0.02)
    await say(stop, "notes ke saath")  # resumed within the hold
    await asyncio.sleep(0.03)
    assert ended == []  # the first pause didn't end it
    await asyncio.sleep(0.1)
    assert ended == [True]  # one turn, one reply
    await stop.cleanup()
