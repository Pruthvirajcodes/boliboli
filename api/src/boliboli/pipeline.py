"""The audio side of one live call, built with Pipecat.

    Plivo audio -> VendorTap -> Sarvam STT -> user turns -> Sarvam LLM -> Sarvam TTS -> Plivo

Sarvam's own voice-activity signals decide when the shop has finished a turn. The shop
can't interrupt the agent (a "haan?" mid-sentence doesn't cut off the recording
notice). This module is the only one that knows Pipecat exists: it hands the call two
hooks, `nudge` (give the agent a note) and `stop`, and reports what was said through
the call's line queue.
"""

import asyncio
import logging
from typing import TYPE_CHECKING

from fastapi import WebSocket
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.frames.frames import (
    EndFrame,
    Frame,
    FunctionCallResultProperties,
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    LLMMessagesAppendFrame,
    ProposedUserStartedSpeakingFrame,
    TTSSpeakFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.runner.utils import parse_telephony_websocket
from pipecat.serializers.plivo import PlivoFrameSerializer
from pipecat.services.llm_service import FunctionCallParams
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language as PipecatLanguage
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.turns.user_start.external_user_turn_start_strategy import (
    ExternalUserTurnStartStrategy,
)
from pipecat.turns.user_stop.external_user_turn_stop_strategy import (
    ExternalUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from .models import Language
from .sarvam import CHAT_MODEL, system_prompt
from .settings import settings

if TYPE_CHECKING:
    from .live import LiveCall

log = logging.getLogger("boliboli.pipeline")

RATE = 8000  # phone audio
# How long a shopkeeper's pause must last before the agent answers. Sarvam ends a turn
# at the first short pause, so "₹10,000... [breath] ...with notes" became two turns
# and two replies.
TURN_HOLD = 1.0  # seconds
CALL_LIMIT = 150  # seconds per answered call
PIPECAT_LANGUAGE: dict[Language, PipecatLanguage] = {
    "hi": PipecatLanguage.HI,
    "kn": PipecatLanguage.KN,
    "ta": PipecatLanguage.TA,
    "en": PipecatLanguage.EN_IN,
}
GOODBYE: dict[Language, tuple[str, str]] = {
    "hi": ("ठीक है, धन्यवाद। हम आपको बताते हैं।", "Okay, thank you. We'll let you know."),
    "kn": ("ಸರಿ, ಧನ್ಯವಾದಗಳು. ಮತ್ತೆ ಕರೆ ಮಾಡ್ತೀನಿ.", "Okay, thank you. I'll call back."),
    "ta": ("சரி, நன்றி. திரும்ப கூப்பிடுறேன்.", "Okay, thanks. I'll call back."),
    "en": (
        "Okay, thank you. We'll get back to you.",
        "Okay, thank you. We'll get back to you.",
    ),
}
END_CALL = FunctionSchema(
    name="end_call",
    description="Hang up. The system says goodbye for you.",
    properties={},
    required=[],
)


class HoldingTurnStop(ExternalUserTurnStopStrategy):
    """Sarvam's end-of-turn, confirmed only after TURN_HOLD seconds of quiet.

    If the shopkeeper speaks again during the hold, the turn stays open and the next
    end-of-turn starts a new hold, so the agent answers the whole thought once.
    """

    def __init__(self) -> None:
        super().__init__()
        self._hold: asyncio.Task | None = None

    async def report_user_turn_stopped(self, **kwargs) -> None:
        await self._cancel_hold()
        self._hold = self.create_task(self._confirm(kwargs), f"{self}::hold")

    async def _confirm(self, kwargs: dict) -> None:
        await asyncio.sleep(TURN_HOLD)
        self._hold = None
        await super().report_user_turn_stopped(**kwargs)

    async def _cancel_hold(self) -> None:
        if self._hold:
            task, self._hold = self._hold, None
            await self.cancel_task(task)

    async def process_frame(self, frame: Frame) -> None:
        if isinstance(
            frame, ProposedUserStartedSpeakingFrame | InterimTranscriptionFrame
        ):
            await self._cancel_hold()  # still talking
        await super().process_frame(frame)

    async def handle_user_turn_stopped(self) -> None:
        await self._cancel_hold()
        await super().handle_user_turn_stopped()

    async def cleanup(self) -> None:
        await self._cancel_hold()
        await super().cleanup()


def turn_strategies() -> UserTurnStrategies:
    """Sarvam starts and ends turns; the shop can't interrupt the agent."""
    return UserTurnStrategies(
        start=[ExternalUserTurnStartStrategy(enable_interruptions=False)],
        stop=[HoldingTurnStop()],
    )


class VendorTap(FrameProcessor):
    """Keeps the last few seconds of the shop's audio, for the proof clip."""

    def __init__(self, call: "LiveCall") -> None:
        super().__init__()
        self.call = call

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            self.call.audio.append(frame.audio)
        await self.push_frame(frame, direction)


async def run_call(ws: WebSocket, call: "LiveCall") -> None:
    """Runs until the call ends: our goodbye, the shop hanging up, or the time limit."""
    _, data = await parse_telephony_websocket(ws)
    call.plivo_uuid = data["call_id"]
    lang = PIPECAT_LANGUAGE[call.shop.language]
    transport = FastAPIWebsocketTransport(
        websocket=ws,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            serializer=PlivoFrameSerializer(
                stream_id=data["stream_id"],
                call_id=data["call_id"],
                auth_id=settings.plivo_auth_id,
                auth_token=settings.plivo_auth_token,
            ),
        ),
    )
    stt = SarvamSTTService(
        api_key=settings.sarvam_api_key,
        settings=SarvamSTTService.Settings(
            model="saaras:v3", language=lang, vad_signals=True
        ),
    )
    llm = SarvamLLMService(
        api_key=settings.sarvam_api_key,
        settings=SarvamLLMService.Settings(
            model=CHAT_MODEL,
            system_instruction=system_prompt(call.search.intent, call.shop),
        ),
    )
    tts = SarvamTTSService(
        api_key=settings.sarvam_api_key,
        settings=SarvamTTSService.Settings(model="bulbul:v3", language=lang),
    )
    context = LLMContext(
        messages=[{"role": "user", "content": "[call connected]"}], tools=[END_CALL]
    )
    turns = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(user_turn_strategies=turn_strategies()),
    )
    worker = PipelineWorker(
        Pipeline(
            [
                transport.input(),
                VendorTap(call),
                stt,
                turns.user(),
                llm,
                tts,
                transport.output(),
                turns.assistant(),
            ]
        ),
        params=PipelineParams(audio_in_sample_rate=RATE, audio_out_sample_rate=RATE),
    )
    bye, bye_en = GOODBYE[call.shop.language]
    ours = {call.opener[0], bye}  # lines we speak directly; reported once, not twice

    async def nudge(note: str) -> None:
        await worker.queue_frame(
            LLMMessagesAppendFrame(
                messages=[{"role": "user", "content": note}], run_llm=True
            )
        )

    async def stop() -> None:
        await worker.cancel()

    async def say_goodbye() -> None:
        if call.pending_anchor or call.ending:
            return
        call.ending = True
        await call.lines.put(("agent", bye, bye_en))
        await worker.queue_frames(
            [TTSSpeakFrame(bye, append_to_context=False), EndFrame()]
        )

    async def end_call(params: FunctionCallParams) -> None:
        if call.pending_anchor:
            await params.result_callback(
                {
                    "ok": False,
                    "reason": "First tell them the price in the [note] and ask for the lower one.",
                }
            )
            return
        await params.result_callback(
            {"ok": True}, properties=FunctionCallResultProperties(run_llm=False)
        )
        await say_goodbye()

    llm.register_function("end_call", end_call)
    call.nudge, call.stop = nudge, stop

    @transport.event_handler("on_client_connected")
    async def _connected(_transport, _ws):
        await call.lines.put(("agent", *call.opener))
        call.last_agent = call.opener[0]
        await worker.queue_frame(TTSSpeakFrame(call.opener[0], append_to_context=True))

    @transport.event_handler("on_client_disconnected")
    async def _disconnected(_transport, _ws):
        await worker.cancel()

    @turns.user().event_handler("on_user_turn_stopped")
    async def _shop_said(_aggregator, _strategy, message):
        if message.content:
            await call.lines.put(("vendor", message.content, call.vendor_audio()))

    @turns.assistant().event_handler("on_assistant_turn_stopped")
    async def _agent_said(_aggregator, message):
        text = (message.content or "").strip()
        if not text or text in ours:
            return
        call.last_agent = text
        call.pending_anchor = False  # the agent has had its turn to use the note
        await call.lines.put(("agent", text, None))

    async def time_limit() -> None:
        await asyncio.sleep(CALL_LIMIT)
        call.pending_anchor = False
        await say_goodbye()

    limiter = asyncio.create_task(time_limit())
    try:
        await WorkerRunner(handle_sigint=False).run(worker)
    finally:
        limiter.cancel()
        call.nudge = call.stop = None
