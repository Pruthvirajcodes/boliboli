"""The audio side of one live call, built with Pipecat.

    Plivo audio -> Sarvam STT -> user turns -> Sarvam LLM -> VoiceFollower
        -> Sarvam TTS -> Plivo -> recorder

The STT detects whatever language the shop speaks, the agent is told to answer in it,
and VoiceFollower switches the voice to match the script of each reply. The recorder
keeps both sides of the whole call as one WAV: the proof behind every answer.

Sarvam's own voice-activity signals decide when the shop has finished a turn. The shop
can't interrupt the agent (a "haan?" mid-sentence doesn't cut off the recording
notice). This module is the only one that knows Pipecat exists: it hands the call a
`stop` hook and reports what was said through the call's line queue.
"""

import asyncio
import logging
import wave
from typing import TYPE_CHECKING

from fastapi import WebSocket
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.frames.frames import (
    CancelFrame,
    EndFrame,
    Frame,
    FunctionCallResultProperties,
    InterimTranscriptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    ProposedUserStartedSpeakingFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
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
from .sarvam import AGENT_OUTCOMES, CHAT_MODEL, call_prompt
from .settings import settings

if TYPE_CHECKING:
    from .phone import LiveCall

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
    "te": PipecatLanguage.TE,
    "ml": PipecatLanguage.ML,
    "mr": PipecatLanguage.MR,
    "bn": PipecatLanguage.BN,
    "gu": PipecatLanguage.GU,
    "pa": PipecatLanguage.PA,
    "od": PipecatLanguage.OR,
    "en": PipecatLanguage.EN_IN,
}
# Unicode blocks of the Indian scripts, and the language each one is spoken in here
SCRIPTS: list[tuple[int, int, Language]] = [
    (0x0900, 0x097F, "hi"),  # Devanagari, also Marathi
    (0x0980, 0x09FF, "bn"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0A80, 0x0AFF, "gu"),
    (0x0B00, 0x0B7F, "od"),
    (0x0B80, 0x0BFF, "ta"),
    (0x0C00, 0x0C7F, "te"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0D00, 0x0D7F, "ml"),
]
GOODBYE: dict[Language, tuple[str, str]] = {
    "hi": ("ठीक है, धन्यवाद। हम आपको बताते हैं।", "Okay, thank you. We'll let you know."),
    "kn": ("ಸರಿ, ಧನ್ಯವಾದಗಳು. ಮತ್ತೆ ಕರೆ ಮಾಡ್ತೀನಿ.", "Okay, thank you. I'll call back."),
    "ta": ("சரி, நன்றி. திரும்ப கூப்பிடுறேன்.", "Okay, thanks. I'll call back."),
    "te": ("సరే, ధన్యవాదాలు. మళ్ళీ కాల్ చేస్తాను.", "Okay, thank you. I'll call back."),
    "ml": ("ശരി, നന്ദി. ഞാൻ തിരിച്ചു വിളിക്കാം.", "Okay, thank you. I'll call back."),
    "mr": ("ठीक आहे, धन्यवाद. मी परत कळवतो.", "Okay, thank you. I'll let you know."),
    "bn": ("ঠিক আছে, ধন্যবাদ। আমি পরে জানাব।", "Okay, thank you. I'll let you know."),
    "gu": ("સારું, આભાર. હું પછી જણાવીશ.", "Okay, thank you. I'll let you know."),
    "pa": ("ਠੀਕ ਹੈ, ਧੰਨਵਾਦ। ਮੈਂ ਬਾਅਦ ਵਿੱਚ ਦੱਸਾਂਗਾ।", "Okay, thank you. I'll let you know."),
    "od": ("ଠିକ ଅଛି, ଧନ୍ୟବାଦ। ମୁଁ ପରେ ଜଣାଇବି।", "Okay, thank you. I'll let you know."),
    "en": (
        "Okay, thank you. We'll get back to you.",
        "Okay, thank you. We'll get back to you.",
    ),
}
# Said instead of the goodbye when the shop asked something only the customer knows
CHECK_BACK: dict[Language, tuple[str, str]] = {
    "hi": (
        "ठीक है, मैं कस्टमर से पूछकर दो मिनट में वापस कॉल करता हूँ। धन्यवाद।",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "kn": (
        "ಸರಿ, ನಾನು ಕಸ್ಟಮರ್ ಹತ್ತಿರ ಕೇಳಿ ಎರಡು ನಿಮಿಷದಲ್ಲಿ ಮತ್ತೆ ಕರೆ ಮಾಡ್ತೀನಿ. ಧನ್ಯವಾದಗಳು.",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "ta": (
        "சரி, கஸ்டமர்கிட்ட கேட்டுட்டு ரெண்டு நிமிஷத்துல திரும்ப கூப்பிடுறேன். நன்றி.",
        "Okay, I'll check with the customer and call you back in two minutes. Thanks.",
    ),
    "te": (
        "సరే, కస్టమర్‌ని అడిగి రెండు నిమిషాల్లో మళ్ళీ కాల్ చేస్తాను. ధన్యవాదాలు.",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "ml": (
        "ശരി, കസ്റ്റമറോട് ചോദിച്ചിട്ട് രണ്ട് മിനിറ്റിനുള്ളിൽ തിരിച്ചു വിളിക്കാം. നന്ദി.",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "mr": (
        "ठीक आहे, मी कस्टमरला विचारून दोन मिनिटांत परत कॉल करतो. धन्यवाद.",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "bn": (
        "ঠিক আছে, আমি কাস্টমারকে জিজ্ঞেস করে দুই মিনিটে আবার ফোন করছি। ধন্যবাদ।",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "gu": (
        "સારું, હું કસ્ટમરને પૂછીને બે મિનિટમાં ફરી કૉલ કરું છું. આભાર.",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "pa": (
        "ਠੀਕ ਹੈ, ਮੈਂ ਕਸਟਮਰ ਨੂੰ ਪੁੱਛ ਕੇ ਦੋ ਮਿੰਟ ਵਿੱਚ ਦੁਬਾਰਾ ਕਾਲ ਕਰਦਾ ਹਾਂ। ਧੰਨਵਾਦ।",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "od": (
        "ଠିକ ଅଛି, ମୁଁ କଷ୍ଟମରଙ୍କୁ ପଚାରି ଦୁଇ ମିନିଟରେ ପୁଣି କଲ କରିବି। ଧନ୍ୟବାଦ।",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
    "en": (
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
        "Okay, I'll check with the customer and call you back in two minutes. Thank you.",
    ),
}
END_CALL = FunctionSchema(
    name="end_call",
    description="Hang up, saying how the call went. The system says goodbye for you.",
    properties={
        "outcome": {
            "type": "string",
            "enum": list(AGENT_OUTCOMES),
            "description": "How the call ended.",
        },
        "note": {
            "type": "string",
            "description": "callback_later: when they said to call. "
            "needs_info: the question the shop asked that you couldn't answer.",
        },
    },
    required=["outcome"],
)


def farewell(outcome: str | None, language: Language) -> tuple[str, str]:
    """What the agent says as it hangs up: a promise to call back if the shop is owed
    an answer, a plain goodbye otherwise."""
    return (CHECK_BACK if outcome == "needs_info" else GOODBYE)[language]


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


def script_language(text: str, current: Language) -> Language | None:
    """The language a line is written in, judged by its script; None if it has no letters.

    Devanagari keeps the current language when that's Marathi. Latin text is English
    only with no Indian letters at all, so "₹200" or a brand name doesn't switch.
    """
    counts: dict[Language, int] = {}
    latin = 0
    for ch in text:
        code = ord(ch)
        if ch.isascii():
            latin += ch.isalpha()
            continue
        for start, end, lang in SCRIPTS:
            if start <= code <= end:
                counts[lang] = counts.get(lang, 0) + 1
                break
    if counts:
        lang = max(counts, key=lambda k: counts[k])
        return "mr" if lang == "hi" and current == "mr" else lang
    return "en" if latin >= 3 else None


# How much of a reply in Latin letters is held before it is taken to be English.
# A reply in an Indian language shows its script within a word or two.
LATIN_ENOUGH = 80  # characters


def has_indic(text: str) -> bool:
    return any(start <= ord(ch) <= end for ch in text for start, end, _ in SCRIPTS)


class VoiceFollower(FrameProcessor):
    """Chooses the voice once per reply, from how the reply begins.

    The model's text arrives in small pieces. Judging each piece alone made a Kannada
    reply that ends "₹10,000 per month" switch to the English voice mid-sentence, and
    left the goodbye in English. So the start of a reply is held until its language is
    clear: the first Indian letter settles it at once, and English words inside it are
    ignored. Only a reply with no Indian letters at all is spoken in English.
    """

    def __init__(self, call: "LiveCall") -> None:
        super().__init__()
        self.call = call
        # The start of the reply in progress, while its language is still unknown
        self._held: list[LLMTextFrame] = []
        self._decided = False

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction is not FrameDirection.DOWNSTREAM:
            await self.push_frame(frame, direction)
            return
        if isinstance(frame, LLMTextFrame):
            if self._decided:
                await self.push_frame(frame, direction)  # the voice is chosen
                return
            self._held.append(frame)
            text = "".join(f.text for f in self._held)
            if has_indic(text) or len(text) >= LATIN_ENOUGH:
                await self._release()
            return
        if isinstance(frame, TTSSpeakFrame):
            # A whole line of ours (the opener, the goodbye): judged as one piece
            await self._release()
            await self._speak_in(script_language(frame.text, self.call.language))
        elif isinstance(frame, LLMFullResponseStartFrame):
            await self._release()
            self._decided = False
        elif isinstance(frame, LLMFullResponseEndFrame | EndFrame | CancelFrame):
            await self._release()  # a short reply in Latin letters: it was English
            self._decided = False
        await self.push_frame(frame, direction)

    async def _release(self) -> None:
        """Chooses the voice from the held start of the reply, then lets it through."""
        if not self._held:
            return
        held, self._held = self._held, []
        text = "".join(f.text for f in held)
        await self._speak_in(script_language(text, self.call.language))
        self._decided = True
        for frame in held:
            await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    async def _speak_in(self, lang: Language | None) -> None:
        if lang is None or lang == self.call.language:
            return
        log.info("call %s: speaking %s now", self.call.call_id, lang)
        self.call.language = lang
        await self.push_frame(
            TTSUpdateSettingsFrame(
                delta=SarvamTTSService.Settings(language=PIPECAT_LANGUAGE[lang])
            )
        )


def save_recording(call_id: str, audio: bytes, sample_rate: int, channels: int) -> str:
    """The whole call as a WAV under the clips folder; returns the URL it is served at."""
    folder = settings.data_dir / "clips"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{call_id}.wav"
    with wave.open(str(folder / name), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(audio)
    return f"/clips/live/{name}"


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
            # No language: Sarvam detects it, so a shop can answer in any of them
            model="saaras:v3",
            language=None,
            vad_signals=True,
        ),
    )
    llm = SarvamLLMService(
        api_key=settings.sarvam_api_key,
        settings=SarvamLLMService.Settings(
            model=CHAT_MODEL,
            system_instruction=call_prompt(call.brief, call.shop, call.record),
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
    # Both sides of the call, mixed to one channel, written out when the call ends
    recorder = AudioBufferProcessor(num_channels=1, auto_start_recording=True)
    worker = PipelineWorker(
        Pipeline(
            [
                transport.input(),
                stt,
                turns.user(),
                llm,
                VoiceFollower(call),
                tts,
                transport.output(),
                recorder,
                turns.assistant(),
            ]
        ),
        params=PipelineParams(audio_in_sample_rate=RATE, audio_out_sample_rate=RATE),
    )
    ours = {  # spoken directly, not by the model
        call.opener[0],
        *(bye for bye, _ in GOODBYE.values()),
        *(bye for bye, _ in CHECK_BACK.values()),
    }

    @recorder.event_handler("on_audio_data")
    async def _recorded(_recorder, audio: bytes, sample_rate: int, channels: int):
        if audio:
            call.recording_url = save_recording(
                call.call_id, audio, sample_rate, channels
            )

    async def stop() -> None:
        await worker.cancel()

    async def say_goodbye() -> None:
        if call.ending:
            return
        call.ending = True
        # In whatever language the call is in now
        bye, bye_en = farewell(call.outcome, call.language)
        await call.lines.put(("agent", bye, bye_en))
        await worker.queue_frames(
            [TTSSpeakFrame(bye, append_to_context=False), EndFrame()]
        )

    async def end_call(params: FunctionCallParams) -> None:
        outcome = params.arguments.get("outcome")
        if outcome in AGENT_OUTCOMES:
            call.outcome = outcome
        note = params.arguments.get("note")
        if isinstance(note, str) and note.strip():
            call.note = note.strip()[:200]
        await params.result_callback(
            {"ok": True}, properties=FunctionCallResultProperties(run_llm=False)
        )
        await say_goodbye()

    llm.register_function("end_call", end_call)
    call.stop = stop

    @transport.event_handler("on_client_connected")
    async def _connected(_transport, _ws):
        await call.lines.put(("agent", *call.opener))
        await worker.queue_frame(TTSSpeakFrame(call.opener[0], append_to_context=True))

    @transport.event_handler("on_client_disconnected")
    async def _disconnected(_transport, _ws):
        await worker.cancel()

    @turns.user().event_handler("on_user_turn_stopped")
    async def _shop_said(_aggregator, _strategy, message):
        if message.content:
            await call.lines.put(("vendor", message.content, None))

    @turns.assistant().event_handler("on_assistant_turn_stopped")
    async def _agent_said(_aggregator, message):
        text = (message.content or "").strip()
        if not text or text in ours:
            return
        await call.lines.put(("agent", text, None))

    async def time_limit() -> None:
        await asyncio.sleep(CALL_LIMIT)
        await say_goodbye()

    limiter = asyncio.create_task(time_limit())
    try:
        await WorkerRunner(handle_sigint=False).run(worker)
    finally:
        limiter.cancel()
        call.stop = None
