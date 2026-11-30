"""SIM mode: scripted vendors so the whole flow runs with no keys and no phone credits.

The vendors are scripted, but the agent side is real: the coordinator decides
when to anchor, vendors concede only down to their floor, every quote is saved
to the index with its clip, and numbers asked in the last 24 hours are skipped.
Vendor clips were recorded offline with macOS voices (scripts/make_sim_clips.sh).
"""

import asyncio
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from .coordinator import ANCHOR_STEP, Search, index_first
from .models import (
    AnchorUsed,
    CallEnded,
    CallLine,
    CallStarted,
    CallStatus,
    Cost,
    Fact,
    Language,
    QuoteHeard,
    SearchDone,
    Shop,
    Speaker,
)
from .store import Store

STEP = 1.3  # seconds between turns, so the demo reads at a human pace
TIME_SCALE = 1.0  # tests run the same script faster; the order of events is unchanged


@dataclass
class Line:
    said: str
    said_en: str
    clip: str | None = None


@dataclass
class Vendor:
    shop: Shop
    price: int
    floor: int
    costs: list[Cost]
    pickup: float
    anchor_at: float
    quote: Line | None = None
    readback: Line | None = None
    yes: Line | None = None
    hidden: Line | None = None
    concede: Line | None = None
    refuse: Line | None = None
    status: CallStatus = "done"
    reason: str | None = None


AGENT: dict[Language, dict[str, tuple[str, str]]] = {
    "kn": {
        "greet": (
            "ನಮಸ್ಕಾರ, ಈ ಕರೆ ರೆಕಾರ್ಡ್ ಆಗುತ್ತಿದೆ. ಸಿಂಗಲ್ ರೂಮ್ ಬಾಡಿಗೆ ಎಷ್ಟು?",
            "Hello, this call is recorded. What is the rent for a single room?",
        ),
        "hidden_q": (
            "ಡೆಪಾಸಿಟ್ ಮತ್ತು ಕರೆಂಟ್ ಬಿಲ್ ಎಷ್ಟು?",
            "How much are the deposit and electricity?",
        ),
        "anchor": (
            "ಪಕ್ಕದಲ್ಲಿ ₹{anchor}ಕ್ಕೆ ಸಿಗ್ತಿದೆ, ₹{ask} ಮಾಡ್ತೀರಾ?",
            "Nearby it's ₹{anchor}. Will you do ₹{ask}?",
        ),
        "bye": ("ಧನ್ಯವಾದಗಳು, ಮತ್ತೆ ಕರೆ ಮಾಡ್ತೀನಿ.", "Thank you, I'll call back."),
    },
    "hi": {
        "greet": (
            "नमस्ते, यह कॉल रिकॉर्ड हो रही है। सिंगल रूम का किराया कितना है?",
            "Hello, this call is recorded. What is the rent for a single room?",
        ),
        "hidden_q": (
            "डिपॉज़िट और बिजली का कितना लगेगा?",
            "How much for the deposit and electricity?",
        ),
        "anchor": (
            "भैया, पास में ₹{anchor} में मिल रहा है, ₹{ask} करोगे?",
            "Bhaiya, nearby it's ₹{anchor}. Will you do ₹{ask}?",
        ),
        "bye": ("धन्यवाद, हम बताते हैं।", "Thank you, we'll let you know."),
    },
    "ta": {
        "greet": (
            "வணக்கம், இந்த அழைப்பு பதிவு செய்யப்படுகிறது. சிங்கிள் ரூம் வாடகை எவ்வளவு?",
            "Hello, this call is recorded. What is the rent for a single room?",
        ),
        "hidden_q": (
            "அட்வான்ஸ், கரண்ட் பில் எவ்வளவு?",
            "How much are the advance and electricity?",
        ),
        "anchor": (
            "பக்கத்துல ₹{anchor}க்கு கிடைக்குது, ₹{ask} பண்ணுவீங்களா?",
            "Nearby it's ₹{anchor}. Will you do ₹{ask}?",
        ),
        "bye": ("நன்றி, திரும்ப கூப்பிடுறேன்.", "Thanks, I'll call back."),
    },
}


def _shop(id: str, name: str, phone: str, language: Language) -> Shop:
    return Shop(id=id, name=name, phone=phone, area="Koramangala", language=language)


VENDORS: list[Vendor] = [
    Vendor(
        shop=_shop("sri-lakshmi", "Sri Lakshmi PG", "+91 98450 11234", "kn"),
        price=14000,
        floor=14000,
        costs=[
            Cost(label="Deposit", amount=28000, note="2 months"),
            Cost(label="Electricity", amount=800, note="approx."),
        ],
        pickup=1.0,
        anchor_at=12.5,
        quote=Line(
            "ಸಿಂಗಲ್ ರೂಮ್ ಹದಿನಾಲ್ಕು ಸಾವಿರ, ಪವರ್ ಬ್ಯಾಕಪ್ ಇದೆ.",
            "Single room is fourteen thousand, power backup is there.",
            "kn-quote",
        ),
        readback=Line("ಹದಿನಾಲ್ಕು ಸಾವಿರ, ಸರಿನಾ?", "Fourteen thousand, right?"),
        yes=Line("ಹೌದು.", "Yes."),
        hidden=Line(
            "ಡೆಪಾಸಿಟ್ ಎರಡು ತಿಂಗಳು, ಕರೆಂಟ್ ಬಿಲ್ ಬೇರೆ.",
            "Deposit is two months, electricity is extra.",
            "kn-hidden",
        ),
        refuse=Line("ಇಲ್ಲ ಸಾರ್, ಹದಿನಾಲ್ಕು ಫಿಕ್ಸ್.", "No sir, fourteen is fixed.", "kn-refuse"),
    ),
    Vendor(
        shop=_shop("comfort-stay", "Comfort Stay PG", "+91 99001 45678", "hi"),
        price=13500,
        floor=12500,
        costs=[
            Cost(label="Deposit", amount=13500, note="1 month"),
            Cost(label="Electricity", amount=0, note="included"),
        ],
        pickup=1.6,
        anchor_at=10.5,
        quote=Line(
            "सिंगल रूम साढ़े तेरह हज़ार, पावर बैकअप है।",
            "Single room is thirteen and a half thousand, power backup is there.",
            "hi-quote",
        ),
        readback=Line("साढ़े तेरह हज़ार, सही?", "Thirteen and a half thousand, right?"),
        yes=Line("हाँ जी।", "Yes."),
        hidden=Line(
            "डिपॉज़िट एक महीना, बिजली शामिल है।",
            "Deposit is one month, electricity included.",
            "hi-hidden",
        ),
        concede=Line(
            "ठीक है, साढ़े बारह हज़ार कर देंगे।",
            "Okay, we'll do twelve and a half thousand.",
            "hi-concede",
        ),
    ),
    Vendor(
        shop=_shop("green-nest", "Green Nest PG", "+91 80412 77890", "ta"),
        price=13000,
        floor=13000,
        costs=[
            Cost(label="Advance", amount=13000, note="1 month"),
            Cost(label="Electricity", amount=600, note="approx."),
        ],
        pickup=2.2,
        anchor_at=14.5,
        quote=Line(
            "சிங்கிள் ரூம் பதிமூன்றாயிரம், பவர் பேக்கப் இருக்கு.",
            "Single room is thirteen thousand, power backup is there.",
            "ta-quote",
        ),
        readback=Line("பதிமூன்றாயிரம், சரியா?", "Thirteen thousand, right?"),
        yes=Line("ஆமா.", "Yes."),
        hidden=Line(
            "அட்வான்ஸ் ஒரு மாசம், கரண்ட் பில் தனி.",
            "Advance is one month, electricity is separate.",
            "ta-hidden",
        ),
        refuse=Line(
            "பதிமூன்றாயிரம் தான் கடைசி.", "Thirteen thousand is the last price.", "ta-refuse"
        ),
    ),
    Vendor(
        shop=_shop("royal-residency", "Royal Residency PG", "+91 97310 22001", "hi"),
        price=0,
        floor=0,
        costs=[],
        pickup=1.4,
        anchor_at=0,
        status="switched_off",
        reason="Phone switched off. Not retrying.",
    ),
]

# Already in the public index from someone's earlier search: answered with zero calls.
INDEXED = Fact(
    shop=_shop("sai-comforts", "Sai Comforts PG", "+91 98861 30420", "en"),
    category="pg",
    amount=13800,
    costs=[
        Cost(label="Deposit", amount=13800, note="1 month"),
        Cost(label="Electricity", amount=0, note="included"),
    ],
    clip_url="/clips/en-indexed.m4a",
    said="Single room is thirteen thousand eight hundred, with power backup.",
    said_en="Single room is thirteen thousand eight hundred, with power backup.",
    verified_at=datetime.now(UTC),
)


def seed(store: Store) -> None:
    """Someone asked two days ago, so the first search gets one instant answer."""
    store.save_fact(
        INDEXED.model_copy(
            update={"verified_at": datetime.now(UTC) - timedelta(days=2)}
        )
    )


def _clip(name: str) -> str:
    return f"/clips/{name}.m4a"


@dataclass
class _Call:
    search: Search
    store: Store
    vendor: Vendor
    call_id: str
    amount: int = 0
    t0: float = field(default_factory=lambda: asyncio.get_running_loop().time())

    async def at(self, seconds: float) -> None:
        delay = self.t0 + seconds * TIME_SCALE - asyncio.get_running_loop().time()
        if delay > 0:
            await asyncio.sleep(delay)

    def say(self, speaker: Speaker, said: str, said_en: str) -> None:
        self.search.emit(
            CallLine(call_id=self.call_id, speaker=speaker, said=said, said_en=said_en)
        )

    def agent(self, key: str, **fmt: str) -> None:
        said, said_en = AGENT[self.vendor.shop.language][key]
        self.say("agent", said.format(**fmt), said_en.format(**fmt))

    def heard_price(self, line: Line, amount: int, previous: int | None = None) -> None:
        self.say("vendor", line.said, line.said_en)
        fact = Fact(
            shop=self.vendor.shop,
            category=self.search.intent.category,
            amount=amount,
            costs=self.vendor.costs,
            clip_url=_clip(line.clip or ""),
            said=line.said,
            said_en=line.said_en,
            verified_at=datetime.now(UTC),
        )
        self.store.save_fact(fact)
        self.amount = amount
        self.search.report_quote(self.call_id, amount)
        self.search.emit(QuoteHeard(call_id=self.call_id, fact=fact, previous=previous))

    async def run(self) -> None:
        v = self.vendor
        self.search.emit(CallStarted(call_id=self.call_id, shop=v.shop))
        self.store.record_ask(v.shop.phone, self.search.intent.category, v.shop.area)
        await self.at(v.pickup)
        if v.status != "done":
            self.search.emit(
                CallEnded(call_id=self.call_id, status=v.status, reason=v.reason)
            )
            return
        assert v.quote and v.readback and v.yes and v.hidden
        steps = iter(range(1, 20))
        self.agent("greet")
        await self.at(v.pickup + STEP * next(steps))
        self.heard_price(v.quote, v.price)
        await self.at(v.pickup + STEP * next(steps))
        self.say(
            "agent", v.readback.said, v.readback.said_en
        )  # read back before trusting a number
        await self.at(v.pickup + STEP * next(steps))
        self.say(
            "vendor", v.yes.said, v.yes.said_en
        )  # backchannel, not an interruption
        await self.at(v.pickup + STEP * next(steps))
        self.agent("hidden_q")
        await self.at(v.pickup + STEP * next(steps))
        self.say("vendor", v.hidden.said, v.hidden.said_en)

        await self.at(v.anchor_at)
        if best := self.search.anchor_for(self.call_id, self.amount):
            ask = best.amount - ANCHOR_STEP
            self.search.emit(
                AnchorUsed(
                    call_id=self.call_id,
                    anchor=best.amount,
                    ask=ask,
                    source_call_id=best.call_id,
                )
            )
            self.agent("anchor", anchor=f"{best.amount:,}", ask=f"{ask:,}")
            await self.at(v.anchor_at + STEP)
            if v.concede and v.floor <= best.amount:
                self.heard_price(v.concede, v.floor, previous=self.amount)
            elif v.refuse:
                self.say("vendor", v.refuse.said, v.refuse.said_en)
            await self.at(v.anchor_at + STEP * 2)
        self.agent("bye")
        self.search.emit(CallEnded(call_id=self.call_id, status="done"))


async def run_search(search: Search, store: Store) -> None:
    intent = search.intent
    # SIM only scripts PGs. They answer for whichever area was asked, so any area demos.
    vendors = (
        [
            replace(v, shop=v.shop.model_copy(update={"area": intent.area}))
            for v in VENDORS
        ]
        if intent.category == "pg"
        else []
    )
    to_call = index_first(search, store, [v.shop for v in vendors])
    calls = [
        _Call(search, store, v, call_id=f"{search.id}-{i}")
        for i, v in enumerate(v for v in vendors if v.shop in to_call)
    ]
    await asyncio.gather(*(c.run() for c in calls))
    search.emit(SearchDone(best_call_id=search.best.call_id if search.best else None))
