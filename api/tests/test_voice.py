"""The voice follows the language of a whole reply, not of each streamed piece."""

from typing import cast

import pytest
from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from boliboli import pipeline
from boliboli.models import Language
from boliboli.phone import LiveCall

pytestmark = pytest.mark.anyio


class Call:
    call_id = "c1"

    def __init__(self, language: Language) -> None:
        self.language: Language = language


def follower(language: Language) -> tuple[pipeline.VoiceFollower, Call, list[str]]:
    """A follower whose output is recorded: text as it is, a voice switch as "->xx"."""
    call = Call(language)
    out: list[str] = []
    voice = pipeline.VoiceFollower(cast(LiveCall, call))

    async def push(
        frame: Frame, direction: FrameDirection = FrameDirection.DOWNSTREAM
    ) -> None:
        if isinstance(frame, TTSUpdateSettingsFrame):
            out.append(f"->{call.language}")
        elif isinstance(frame, LLMTextFrame | TTSSpeakFrame):
            out.append(frame.text)

    voice.push_frame = push  # type: ignore[method-assign]
    return voice, call, out


async def reply(voice: pipeline.VoiceFollower, *pieces: str) -> None:
    down = FrameDirection.DOWNSTREAM
    await voice.process_frame(LLMFullResponseStartFrame(), down)
    for piece in pieces:
        await voice.process_frame(LLMTextFrame(piece), down)
    await voice.process_frame(LLMFullResponseEndFrame(), down)


@pytest.mark.parametrize(
    ("text", "current", "language"),
    [
        ("ಸರಿ, ಎಷ್ಟು ಆಗುತ್ತೆ?", "hi", "kn"),  # the shop switched to Kannada
        ("ठीक है, कितने का है?", "kn", "hi"),
        ("ठीक आहे", "mr", "mr"),  # Devanagari stays Marathi in a Marathi call
        ("Okay, how much is it?", "hi", "en"),
        ("₹200", "hi", None),  # no letters: no switch
        ("Dolo 650 ठीक है", "hi", "hi"),  # a brand name inside Hindi
        ("ಸರಿ, ₹10,000 per month, deposit two months", "kn", "kn"),  # English inside
        ("ok", "kn", None),  # too little to call it English
    ],
)
def test_script_language(
    text: str, current: Language, language: Language | None
) -> None:
    assert pipeline.script_language(text, current) == language


async def test_english_words_inside_a_kannada_reply_keep_the_kannada_voice() -> None:
    voice, call, out = follower("kn")
    await reply(
        voice, "ಸರಿ, ", "ಬಾಡಿಗೆ ", "₹10,000 ", "per month", ", deposit two months."
    )
    assert call.language == "kn" and "->en" not in out
    assert "".join(out) == "ಸರಿ, ಬಾಡಿಗೆ ₹10,000 per month, deposit two months."
    # So the goodbye that follows is still said in Kannada
    assert pipeline.GOODBYE[call.language][0].startswith("ಸರಿ")


async def test_a_reply_that_opens_with_a_price_waits_for_its_first_word() -> None:
    voice, call, out = follower("kn")
    down = FrameDirection.DOWNSTREAM
    await voice.process_frame(LLMFullResponseStartFrame(), down)
    await voice.process_frame(LLMTextFrame("Dolo 650, "), down)
    await voice.process_frame(LLMTextFrame("₹30 "), down)
    assert out == []  # held: Latin so far, but the reply has barely begun
    await voice.process_frame(LLMTextFrame("ಆಗುತ್ತೆ."), down)
    assert out == ["Dolo 650, ", "₹30 ", "ಆಗುತ್ತೆ."] and call.language == "kn"


async def test_the_voice_follows_the_shop_into_another_language_once() -> None:
    voice, call, out = follower("kn")
    await reply(voice, "ठीक है, ", "Dolo 650 ", "कितने का है?")
    assert out == ["->hi", "ठीक है, ", "Dolo 650 ", "कितने का है?"]
    await reply(voice, "अच्छा, ", "thank you.")
    assert out.count("->hi") == 1 and call.language == "hi"


async def test_only_a_reply_wholly_in_latin_letters_is_spoken_in_english() -> None:
    voice, call, out = follower("hi")
    await reply(voice, "Okay, ", "how much ", "is it?")
    assert out == ["->en", "Okay, ", "how much ", "is it?"] and call.language == "en"
    # A long one doesn't wait for its end
    voice, call, out = follower("hi")
    long = "Sure, I will check that with the customer and call you back in two minutes, okay?"
    down = FrameDirection.DOWNSTREAM
    await voice.process_frame(LLMFullResponseStartFrame(), down)
    await voice.process_frame(LLMTextFrame(long), down)
    assert out == ["->en", long]


async def test_a_spoken_line_is_judged_whole_and_other_frames_pass_untouched() -> None:
    voice, _call, out = follower("hi")
    down = FrameDirection.DOWNSTREAM
    passed: list[Frame] = []
    original = voice.push_frame

    async def push(frame: Frame, direction: FrameDirection = down) -> None:
        passed.append(frame)
        await original(frame, direction)

    voice.push_frame = push  # type: ignore[method-assign]
    await voice.process_frame(LLMFullResponseStartFrame(), down)
    await voice.process_frame(LLMTextFrame("Dolo "), down)
    audio = InputAudioRawFrame(audio=b"\0\0", sample_rate=8000, num_channels=1)
    await voice.process_frame(audio, down)  # the shop's audio keeps flowing
    assert audio in passed and out == []  # and doesn't release the held text
    await voice.process_frame(LLMTextFrame("है।"), down)
    bye = pipeline.GOODBYE["kn"][0]
    await voice.process_frame(TTSSpeakFrame(bye), down)
    assert out == ["Dolo ", "है।", "->kn", bye]
