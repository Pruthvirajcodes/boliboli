"""SIM mode: scripted shops, so the whole flow runs with no keys and no phone credits.

The shops are scripted, but everything around them is real: the master agent asks its
questions, phones in rounds, reads each call's summary and writes the answer. Three
scripts cover every request: rooms to rent, medicines, and a general one whose shops
answer the way shops do for anything ("roughly ₹500 to ₹800, final after seeing it").

The agent on these calls behaves the way the live one must: it says the call is
recorded, never bargains, never names a price of its own, and when a shop asks
something it doesn't know it says it will check with the customer and call back.
"""

import asyncio
import logging
from dataclasses import dataclass

from . import playbook
from .models import (
    Brief,
    CallConnected,
    CallEnded,
    CallLine,
    CallRecord,
    CallSummary,
    Chip,
    ChipKind,
    Language,
    Outcome,
    Price,
    Shop,
    Speaker,
    TranscriptLine,
)
from .threads import Found, Thread

log = logging.getLogger("boliboli.scripted")

STEP = 1.3  # seconds between turns, so the demo reads at a human pace
TIME_SCALE = 1.0  # tests run the same scripts faster; the order of events is unchanged
SECONDS_PER_LINE = 4  # how long a spoken turn takes on a real line, for "ended · 0:24"
NO_PICKUP: tuple[Outcome, ...] = ("no_answer", "busy")


@dataclass(frozen=True)
class Line:
    speaker: Speaker
    said: str
    said_en: str


def a(said: str, said_en: str) -> Line:
    return Line("agent", said, said_en)


def v(said: str, said_en: str) -> Line:
    return Line("vendor", said, said_en)


@dataclass(frozen=True)
class Script:
    """One scripted shop: who it is, what is said, and what the call comes to."""

    id: str
    name: str
    phone: str
    language: Language
    ring: float
    summary: CallSummary
    lines: tuple[Line, ...] = ()
    reason: str | None = None
    clip: str | None = None
    # When phoned again with the customer's answer
    callback_lines: tuple[Line, ...] = ()
    callback_summary: CallSummary | None = None


def chip(kind: ChipKind, label: str) -> Chip:
    return Chip(kind=kind, label=label)


# What the agent says, per language. {item} is the request's title.
OPEN: dict[Language, tuple[str, str]] = {
    "kn": (
        "ನಮಸ್ಕಾರ, ಈ ಕರೆ ರೆಕಾರ್ಡ್ ಆಗುತ್ತಿದೆ. ಒಬ್ಬ ಗ್ರಾಹಕರ ಪರವಾಗಿ ಕರೆ ಮಾಡ್ತಿದ್ದೀನಿ: {item}. ಇದೆಯಾ, ಎಷ್ಟು ಆಗುತ್ತೆ?",
        "Hello, this call is recorded. I'm calling for a customer: {item}. Do you have it, and how much is it?",
    ),
    "hi": (
        "नमस्ते, यह कॉल रिकॉर्ड हो रही है। एक ग्राहक की तरफ़ से पूछ रहा हूँ: {item}. मिलेगा क्या, और कितने का है?",
        "Hello, this call is recorded. I'm asking for a customer: {item}. Do you have it, and how much is it?",
    ),
    "ta": (
        "வணக்கம், இந்த அழைப்பு பதிவு செய்யப்படுகிறது. ஒரு வாடிக்கையாளருக்காக கேட்கிறேன்: {item}. இருக்கா, எவ்வளவு ஆகும்?",
        "Hello, this call is recorded. I'm asking for a customer: {item}. Do you have it, and how much is it?",
    ),
    "en": (
        "Hello, this call is recorded. I'm calling for a customer: {item}. Do you have it, and how much is it?",
        "Hello, this call is recorded. I'm calling for a customer: {item}. Do you have it, and how much is it?",
    ),
}
BYE: dict[Language, tuple[str, str]] = {
    "kn": ("ಸರಿ, ಧನ್ಯವಾದಗಳು. ಗ್ರಾಹಕರಿಗೆ ತಿಳಿಸ್ತೀನಿ.", "Okay, thank you. I'll tell the customer."),
    "hi": (
        "ठीक है, धन्यवाद। मैं ग्राहक को बता देता हूँ।",
        "Okay, thank you. I'll tell the customer.",
    ),
    "ta": (
        "சரி, நன்றி. வாடிக்கையாளரிடம் சொல்கிறேன்.",
        "Okay, thanks. I'll tell the customer.",
    ),
    "en": (
        "Okay, thank you. I'll tell the customer.",
        "Okay, thank you. I'll tell the customer.",
    ),
}
CHECK_BACK: dict[Language, tuple[str, str]] = {
    "kn": (
        "ಅದು ನನಗೆ ಗೊತ್ತಿಲ್ಲ. ಗ್ರಾಹಕರನ್ನ ಕೇಳಿ ಎರಡು ನಿಮಿಷದಲ್ಲಿ ಮತ್ತೆ ಕರೆ ಮಾಡ್ತೀನಿ.",
        "I don't know that. I'll check with the customer and call back in about two minutes.",
    ),
    "hi": (
        "यह मुझे पता नहीं है। मैं ग्राहक से पूछकर दो मिनट में वापस कॉल करता हूँ।",
        "I don't know that. I'll check with the customer and call back in about two minutes.",
    ),
    "ta": (
        "அது எனக்குத் தெரியாது. வாடிக்கையாளரிடம் கேட்டு இரண்டு நிமிடத்தில் திரும்ப அழைக்கிறேன்.",
        "I don't know that. I'll check with the customer and call back in about two minutes.",
    ),
    "en": (
        "I don't know that. I'll check with the customer and call back in about two minutes.",
        "I don't know that. I'll check with the customer and call back in about two minutes.",
    ),
}
AGAIN: dict[Language, tuple[str, str]] = {
    "kn": (
        "ನಮಸ್ಕಾರ, ಸ್ವಲ್ಪ ಹೊತ್ತಿನ ಮುಂಚೆ ಕರೆ ಮಾಡಿದ್ದೆ, ಈ ಕರೆ ರೆಕಾರ್ಡ್ ಆಗುತ್ತಿದೆ. ಗ್ರಾಹಕರು ಹೇಳಿದ್ದು: {tell}",
        "Hello, I called a little while ago; this call is recorded. The customer says: {tell}",
    ),
    "hi": (
        "नमस्ते, मैंने थोड़ी देर पहले कॉल किया था, यह कॉल रिकॉर्ड हो रही है। ग्राहक ने बताया: {tell}",
        "Hello, I called a little while ago; this call is recorded. The customer says: {tell}",
    ),
    "ta": (
        "வணக்கம், கொஞ்ச நேரம் முன்னாடி அழைத்தேன், இந்த அழைப்பு பதிவு செய்யப்படுகிறது. வாடிக்கையாளர் சொன்னது: {tell}",
        "Hello, I called a little while ago; this call is recorded. The customer says: {tell}",
    ),
    "en": (
        "Hello, I called a little while ago; this call is recorded. The customer says: {tell}",
        "Hello, I called a little while ago; this call is recorded. The customer says: {tell}",
    ),
}


def _open(lang: Language) -> Line:
    return a(*OPEN[lang])


def _bye(lang: Language) -> Line:
    return a(*BYE[lang])


def _check_back(lang: Language) -> Line:
    return a(*CHECK_BACK[lang])


def _again(lang: Language) -> Line:
    return a(*AGAIN[lang])


RENT: tuple[Script, ...] = (
    Script(
        "sri-lakshmi",
        "Sri Lakshmi PG",
        "+91 98450 11234",
        "kn",
        ring=1.0,
        clip="/clips/kn-quote.m4a",
        lines=(
            _open("kn"),
            v(
                "ಹೌದು, ರೂಮ್ ಇದೆ. ತಿಂಗಳಿಗೆ ಹದಿನಾಲ್ಕು ಸಾವಿರ, ಪವರ್ ಬ್ಯಾಕಪ್ ಇದೆ.",
                "Yes, a room is free. Fourteen thousand a month, with power backup.",
            ),
            a(
                "ಹದಿನಾಲ್ಕು ಸಾವಿರ, ಸರಿ. ಡೆಪಾಸಿಟ್ ಮತ್ತು ಕರೆಂಟ್ ಬಿಲ್ ಹೇಗೆ?",
                "Fourteen thousand, okay. What about the deposit and electricity?",
            ),
            v(
                "ಡೆಪಾಸಿಟ್ ಎರಡು ತಿಂಗಳು, ಕರೆಂಟ್ ಬಿಲ್ ಬೇರೆ.",
                "Deposit is two months, electricity is extra.",
            ),
            _bye("kn"),
        ),
        summary=CallSummary(
            outcome="answered",
            headline="₹14,000 a month, a room is free now.",
            details=["Deposit 2 months", "Electricity extra", "Power backup"],
            chip=chip("price", "₹14,000 / month"),
            price=Price(amount=14000, unit="month"),
        ),
    ),
    Script(
        "comfort-stay",
        "Comfort Stay PG",
        "+91 99001 45678",
        "hi",
        ring=1.6,
        clip="/clips/hi-quote.m4a",
        lines=(
            _open("hi"),
            v(
                "हाँ जी, रूम है। साढ़े तेरह हज़ार महीना, पावर बैकअप है।",
                "Yes, there is a room. Thirteen and a half thousand a month, with power backup.",
            ),
            a(
                "साढ़े तेरह हज़ार, ठीक। डिपॉज़िट और बिजली का क्या है?",
                "Thirteen and a half thousand, okay. What about the deposit and electricity?",
            ),
            v(
                "डिपॉज़िट एक महीना, बिजली शामिल है। खाना भी मिलेगा।",
                "Deposit is one month, electricity is included. Food is there too.",
            ),
            _bye("hi"),
        ),
        summary=CallSummary(
            outcome="answered",
            headline="₹13,500 a month with food, a room is free now.",
            details=["Deposit 1 month", "Electricity included", "Power backup"],
            chip=chip("price", "₹13,500 / month"),
            price=Price(amount=13500, unit="month"),
        ),
    ),
    Script(
        "royal-residency",
        "Royal Residency PG",
        "+91 97310 22001",
        "hi",
        ring=2.4,
        reason="Rang out. Nobody picked up.",
        summary=CallSummary(
            outcome="no_answer",
            headline="Nobody picked up.",
            chip=chip("text", "No answer"),
        ),
    ),
    Script(
        "green-nest",
        "Green Nest PG",
        "+91 80412 77890",
        "ta",
        ring=1.2,
        clip="/clips/ta-quote.m4a",
        lines=(
            _open("ta"),
            v(
                "ரூம் இருக்கு. மாசம் பதிமூன்றாயிரம், பவர் பேக்கப் இருக்கு.",
                "A room is there. Thirteen thousand a month, with power backup.",
            ),
            a(
                "பதிமூன்றாயிரம், சரி. அட்வான்ஸ், கரண்ட் பில் எப்படி?",
                "Thirteen thousand, okay. What about the advance and electricity?",
            ),
            v(
                "அட்வான்ஸ் ஒரு மாசம், கரண்ட் பில் தனி.",
                "Advance is one month, electricity is separate.",
            ),
            _bye("ta"),
        ),
        summary=CallSummary(
            outcome="answered",
            headline="₹13,000 a month, a room is free now.",
            details=["Advance 1 month", "Electricity separate", "Power backup"],
            chip=chip("price", "₹13,000 / month"),
            price=Price(amount=13000, unit="month"),
        ),
    ),
    Script(
        "sai-comforts",
        "Sai Comforts PG",
        "+91 98861 30420",
        "hi",
        ring=1.8,
        lines=(
            _open("hi"),
            v(
                "रूम तो है। पहले यह बताइए, कितने महीने रहना है?",
                "There is a room. First tell me, for how many months will you stay?",
            ),
            _check_back("hi"),
            v("ठीक है, बता दीजिए।", "Okay, let me know."),
        ),
        summary=CallSummary(
            outcome="needs_info",
            headline="Has a room, but wants to know how long the stay is first.",
            chip=chip("text", "Asked a question"),
            question="For how many months do you need the room?",
        ),
        callback_lines=(
            _again("hi"),
            v(
                "अच्छा, ठीक है। तेरह हज़ार आठ सौ महीना, खाना साथ में।",
                "Alright, that works. Thirteen thousand eight hundred a month, food included.",
            ),
            a(
                "तेरह हज़ार आठ सौ, ठीक। डिपॉज़िट कितना है?",
                "Thirteen thousand eight hundred, okay. How much is the deposit?",
            ),
            v(
                "एक महीने का डिपॉज़िट, बिजली शामिल है।",
                "One month's deposit, electricity included.",
            ),
            _bye("hi"),
        ),
        callback_summary=CallSummary(
            outcome="answered",
            headline="₹13,800 a month with food, a room is free.",
            details=["Deposit 1 month", "Electricity included"],
            chip=chip("price", "₹13,800 / month"),
            price=Price(amount=13800, unit="month"),
        ),
    ),
    Script(
        "shanti-nivas",
        "Shanti Nivas PG",
        "+91 90360 55817",
        "kn",
        ring=1.4,
        lines=(
            _open("kn"),
            v(
                "ಓನರ್ ಈಗ ಇಲ್ಲ, ನನಗೆ ರೇಟ್ ಗೊತ್ತಿಲ್ಲ. ಸಂಜೆ ಐದು ಗಂಟೆ ಮೇಲೆ ಕರೆ ಮಾಡಿ.",
                "The owner isn't here now and I don't know the rate. Call after five in the evening.",
            ),
            _bye("kn"),
        ),
        summary=CallSummary(
            outcome="callback_later",
            headline="The owner is out. Call back after 5 pm.",
            chip=chip("text", "After 5 pm"),
            callback_at="after 5 pm",
        ),
    ),
    Script(
        "blue-bells",
        "Blue Bells Residency",
        "+91 80235 90144",
        "en",
        ring=2.0,
        lines=(
            _open("en"),
            v(
                "Sorry, all rooms are full right now. Nothing till next month.",
                "Sorry, all rooms are full right now. Nothing till next month.",
            ),
            _bye("en"),
        ),
        summary=CallSummary(
            outcome="not_available",
            headline="Full. Nothing free until next month.",
            chip=chip("stock", "Full"),
        ),
    ),
)

MEDICINE: tuple[Script, ...] = (
    Script(
        "sri-sai-medicals",
        "Sri Sai Medicals",
        "+91 98455 20931",
        "kn",
        ring=1.0,
        lines=(
            _open("kn"),
            v(
                "ಹೌದು, ಸ್ಟಾಕ್ ಇದೆ. ಒಂದು ಸ್ಟ್ರಿಪ್ ಮೂವತ್ತನಾಲ್ಕು ರೂಪಾಯಿ, ಎಂಆರ್‌ಪಿ.",
                "Yes, it's in stock. Thirty-four rupees a strip, that's the MRP.",
            ),
            a(
                "ಮೂವತ್ತನಾಲ್ಕು, ಸರಿ. ಎಷ್ಟು ಗಂಟೆವರೆಗೆ ಓಪನ್ ಇರುತ್ತೆ?",
                "Thirty-four, okay. How late are you open?",
            ),
            v("ರಾತ್ರಿ ಹತ್ತು ಗಂಟೆವರೆಗೆ.", "Till ten at night."),
            _bye("kn"),
        ),
        summary=CallSummary(
            outcome="answered",
            headline="In stock at ₹34 a strip (MRP).",
            details=["Open till 10 pm"],
            chip=chip("stock", "In stock · ₹34"),
            price=Price(amount=34, unit="strip"),
        ),
    ),
    Script(
        "jeevan-pharmacy",
        "Jeevan Pharmacy",
        "+91 99720 41876",
        "hi",
        ring=1.5,
        lines=(
            _open("hi"),
            v(
                "अभी स्टॉक में नहीं है। कल दोपहर तक आ जाएगा।",
                "It's not in stock right now. It will come by tomorrow afternoon.",
            ),
            _bye("hi"),
        ),
        summary=CallSummary(
            outcome="not_available",
            headline="Out of stock. Expected by tomorrow afternoon.",
            chip=chip("stock", "Out of stock"),
        ),
    ),
    Script(
        "city-care-chemist",
        "City Care Chemist",
        "+91 80417 66520",
        "hi",
        ring=2.0,
        reason="The line was busy.",
        summary=CallSummary(
            outcome="busy",
            headline="The line was busy.",
            chip=chip("text", "Busy"),
        ),
    ),
    Script(
        "wellness-medicals",
        "Wellness Medicals",
        "+91 98860 73312",
        "en",
        ring=1.2,
        lines=(
            _open("en"),
            v(
                "That brand we don't have. Same salt from another company is there, thirty rupees a strip.",
                "That brand we don't have. Same salt from another company is there, thirty rupees a strip.",
            ),
            a(
                "Okay, so not the same brand, only a substitute at thirty. I'll tell the customer.",
                "Okay, so not the same brand, only a substitute at thirty. I'll tell the customer.",
            ),
            v("Yes, we are open till eleven.", "Yes, we are open till eleven."),
            _bye("en"),
        ),
        summary=CallSummary(
            outcome="not_available",
            headline="Doesn't have that brand. Offers a substitute with the same salt at ₹30 a strip.",
            details=["Substitute, not the brand asked for", "Open till 11 pm"],
            chip=chip("stock", "Substitute only"),
        ),
    ),
    Script(
        "lakshmi-medical",
        "Lakshmi Medical Stores",
        "+91 97411 08265",
        "kn",
        ring=1.7,
        lines=(
            _open("kn"),
            v(
                "ಇದೆ, ಆದರೆ ಡಾಕ್ಟರ್ ಪ್ರಿಸ್ಕ್ರಿಪ್ಷನ್ ಇದೆಯಾ?",
                "We have it, but do you have a doctor's prescription?",
            ),
            _check_back("kn"),
            v("ಸರಿ, ಕೇಳಿ ಹೇಳಿ.", "Okay, check and tell me."),
        ),
        summary=CallSummary(
            outcome="needs_info",
            headline="Has it, but asked whether there is a prescription.",
            chip=chip("text", "Asked a question"),
            question="Do you have a doctor's prescription?",
        ),
        callback_lines=(
            _again("kn"),
            v(
                "ಸರಿ ಹಾಗಾದರೆ. ಸ್ಟಾಕ್ ಇದೆ, ಒಂದು ಸ್ಟ್ರಿಪ್ ಮೂವತ್ತೈದು ರೂಪಾಯಿ.",
                "Alright then. It's in stock, thirty-five rupees a strip.",
            ),
            a(
                "ಮೂವತ್ತೈದು, ಸರಿ. ಎಷ್ಟು ಗಂಟೆವರೆಗೆ ಓಪನ್?",
                "Thirty-five, okay. How late are you open?",
            ),
            v("ಒಂಬತ್ತೂವರೆವರೆಗೆ.", "Till nine thirty."),
            _bye("kn"),
        ),
        callback_summary=CallSummary(
            outcome="answered",
            headline="In stock at ₹35 a strip.",
            details=["Open till 9:30 pm"],
            chip=chip("stock", "In stock · ₹35"),
            price=Price(amount=35, unit="strip"),
        ),
    ),
    Script(
        "good-health",
        "Good Health Pharmacy",
        "+91 90080 31457",
        "hi",
        ring=1.3,
        lines=(
            _open("hi"),
            v(
                "फ़ार्मासिस्ट अभी नहीं हैं, मैं नहीं बता पाऊँगा। पाँच बजे के बाद कॉल कीजिए।",
                "The pharmacist isn't here now, I can't say. Call after five.",
            ),
            _bye("hi"),
        ),
        summary=CallSummary(
            outcome="callback_later",
            headline="The pharmacist is out. Call back after 5 pm.",
            chip=chip("text", "After 5 pm"),
            callback_at="after 5 pm",
        ),
    ),
)

GENERAL: tuple[Script, ...] = (
    Script(
        "sri-ganesh",
        "Sri Ganesh Services",
        "+91 98453 76120",
        "hi",
        ring=1.1,
        lines=(
            _open("hi"),
            v(
                "हाँ जी, यह काम हम करते हैं। क़रीब पाँच सौ से आठ सौ रुपये लगेंगे, पक्का देखने के बाद बताएँगे।",
                "Yes, we do this. It will be roughly five hundred to eight hundred rupees; the final price after seeing it.",
            ),
            a(
                "पाँच सौ से आठ सौ, देखने के बाद पक्का। कब तक हो पाएगा?",
                "Five to eight hundred, final after seeing it. When can it be done?",
            ),
            v(
                "आज शाम या कल सुबह, दोनों चलेगा।",
                "This evening or tomorrow morning, either works.",
            ),
            _bye("hi"),
        ),
        summary=CallSummary(
            outcome="answered",
            headline="Does it. Roughly ₹500 to ₹800, final price after seeing it.",
            details=["Free this evening or tomorrow morning"],
            chip=chip("price", "₹500–800"),
        ),
    ),
    Script(
        "national-works",
        "National Works",
        "+91 99864 20357",
        "kn",
        ring=1.6,
        lines=(
            _open("kn"),
            v(
                "ಓನರ್ ಈಗ ಇಲ್ಲ, ನಾನು ಹೇಳಕ್ಕಾಗಲ್ಲ. ಸಂಜೆ ಐದು ಗಂಟೆ ಮೇಲೆ ಕರೆ ಮಾಡಿ.",
                "The owner isn't in and I can't say. Call after five in the evening.",
            ),
            _bye("kn"),
        ),
        summary=CallSummary(
            outcome="not_owner",
            headline="The owner is not in. Call after 5 pm.",
            chip=chip("text", "After 5 pm"),
            callback_at="after 5 pm",
        ),
    ),
    Script(
        "city-point",
        "City Point",
        "+91 80265 11983",
        "hi",
        ring=2.4,
        reason="Rang out. Nobody picked up.",
        summary=CallSummary(
            outcome="no_answer",
            headline="Nobody picked up.",
            chip=chip("text", "No answer"),
        ),
    ),
    Script(
        "balaji-enterprises",
        "Balaji Enterprises",
        "+91 97399 84410",
        "kn",
        ring=1.2,
        lines=(
            _open("kn"),
            v(
                "ಹೌದು, ಮಾಡ್ತೀವಿ. ಏಳುನೂರು ರೂಪಾಯಿ ಆಗುತ್ತೆ, ಇವತ್ತೇ ಮಾಡಬಹುದು.",
                "Yes, we do it. It will be seven hundred rupees, and we can do it today.",
            ),
            a(
                "ಏಳುನೂರು, ಸರಿ. ಬೇರೆ ಏನಾದರೂ ಚಾರ್ಜ್ ಇದೆಯಾ?",
                "Seven hundred, okay. Is there any other charge?",
            ),
            v("ಇಲ್ಲ, ಅಷ್ಟೇ.", "No, that's all."),
            _bye("kn"),
        ),
        summary=CallSummary(
            outcome="answered",
            headline="₹700, and it can be done today.",
            details=["No other charges"],
            chip=chip("price", "₹700"),
            price=Price(amount=700, unit=""),
        ),
    ),
    Script(
        "new-royal",
        "New Royal Traders",
        "+91 98801 53246",
        "hi",
        ring=1.8,
        lines=(
            _open("hi"),
            v(
                "हो जाएगा। पर पहले यह बताइए, कब चाहिए, आज या कल?",
                "It can be done. But first tell me, when do you need it, today or tomorrow?",
            ),
            _check_back("hi"),
            v("ठीक है, पूछकर बताइए।", "Okay, ask and let me know."),
        ),
        summary=CallSummary(
            outcome="needs_info",
            headline="Can do it, but asked when it is needed.",
            chip=chip("text", "Asked a question"),
            question="When do you need it, today or tomorrow?",
        ),
        callback_lines=(
            _again("hi"),
            v(
                "ठीक है, हो जाएगा। छह सौ रुपये लगेंगे।",
                "Okay, that can be done. It will be six hundred rupees.",
            ),
            a(
                "छह सौ, ठीक। और कुछ अलग से लगेगा?",
                "Six hundred, okay. Anything extra on top?",
            ),
            v("नहीं, बस इतना ही।", "No, just that."),
            _bye("hi"),
        ),
        callback_summary=CallSummary(
            outcome="answered",
            headline="₹600, and the timing works.",
            details=["No other charges"],
            chip=chip("price", "₹600"),
            price=Price(amount=600, unit=""),
        ),
    ),
    Script(
        "annapurna-stores",
        "Annapurna Stores",
        "+91 90199 27764",
        "en",
        ring=1.4,
        lines=(
            _open("en"),
            v("No, sorry, we don't do this here.", "No, sorry, we don't do this here."),
            _bye("en"),
        ),
        summary=CallSummary(
            outcome="not_available",
            headline="Doesn't do this.",
            chip=chip("yes_no", "No"),
        ),
    ),
)

SCRIPTS: dict[str, tuple[Script, ...]] = {
    "rent": RENT,
    "medicine": MEDICINE,
    "general": GENERAL,
}
BY_SHOP: dict[str, Script] = {
    f"sim-{s.id}": s for scripts in SCRIPTS.values() for s in scripts
}


def scripts_for(brief: Brief) -> tuple[Script, ...]:
    """The scripted shops for a request: rooms, medicines, or the general ones."""
    scenario = playbook.BY_ID.get(brief.scenario)
    return SCRIPTS.get(scenario.kind.lstrip("~") if scenario else "", GENERAL)


class Scripted:
    """Both halves of SIM mode: where shops come from, and what happens on a call."""

    async def find(self, brief: Brief) -> Found:
        area = brief.area or brief.city
        shops = [
            Shop(
                id=f"sim-{s.id}",
                name=s.name,
                phone=s.phone,
                area=area,
                language=s.language,
                source="sim",
            )
            for s in scripts_for(brief)
        ]
        return Found(
            shops, f"Found {len(shops)} {brief.call} places near {area} (simulated)."
        )

    async def call(
        self, thread: Thread, brief: Brief, record: CallRecord
    ) -> CallSummary:
        try:
            return await self._run(thread, brief, record)
        except Exception:  # a broken script must never take the turn down with it
            log.exception("scripted call %s failed", record.call_id)
            thread.emit(
                CallEnded(
                    call_id=record.call_id, outcome="failed", reason="The call failed."
                )
            )
            return CallSummary(outcome="failed", headline="The call failed.")

    async def _run(
        self, thread: Thread, brief: Brief, record: CallRecord
    ) -> CallSummary:
        script = BY_SHOP.get(record.shop.id)
        if script is None:
            raise LookupError(f"no script for {record.shop.id}")
        again = record.callback and bool(script.callback_lines)
        lines = script.callback_lines if again else script.lines
        summary = (script.callback_summary if again else None) or script.summary
        summary = summary.model_copy(
            deep=True
        )  # the script's own copy stays as written

        await asyncio.sleep(script.ring * TIME_SCALE)
        if summary.outcome in NO_PICKUP or not lines:
            thread.emit(
                CallEnded(
                    call_id=record.call_id,
                    outcome=summary.outcome,
                    reason=script.reason,
                )
            )
            return summary

        thread.emit(CallConnected(call_id=record.call_id))
        for n, line in enumerate(lines):
            said, said_en = (
                text.replace("{item}", brief.title).replace("{tell}", record.tell or "")
                for text in (line.said, line.said_en)
            )
            record.lines.append(
                TranscriptLine(speaker=line.speaker, said=said, said_en=said_en)
            )
            thread.emit(
                CallLine(
                    call_id=record.call_id,
                    speaker=line.speaker,
                    said=said,
                    said_en=said_en,
                    n=n,
                )
            )
            await asyncio.sleep(STEP * TIME_SCALE)
        record.seconds = len(lines) * SECONDS_PER_LINE
        record.recording_url = script.clip if summary.outcome == "answered" else None
        thread.emit(
            CallEnded(
                call_id=record.call_id,
                outcome=summary.outcome,
                seconds=record.seconds,
                recording_url=record.recording_url,
            )
        )
        return summary
