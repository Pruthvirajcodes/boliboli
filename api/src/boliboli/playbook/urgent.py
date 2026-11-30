"""Emergencies: speed first, price last. Answers go stale within the hour."""

from . import A, Scenario

BLOOD_GROUP = r"\b(a|b|ab|o)\s*(\+|-|\+ve|-ve|positive|negative|pos|neg)(?!\w)"

SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "urgent-blood",
        "urgent",
        "Blood or platelets needed",
        words=(
            "~blood",
            "blood bank",
            "platelets",
            "plasma",
            "units of blood",
            "blood needed",
            "blood donor",
            "o negative",
            "o positive",
            "ab positive",
            "b negative",
            "sdp",
            "prbc",
            "khoon",
        ),
        call="blood bank",
        ask=(
            A("Which blood group, and how many units?", BLOOD_GROUP),
            A(
                "Whole blood, platelets or plasma?",
                r"\b(whole|platelets?|plasma|sdp|rdp|prbc|packed)\b",
            ),
            A(
                "Which hospital is the patient in?",
                r"\b(hospital|nursing home|manipal|apollo|fortis|aiims|st\.? ?john|narayana|aster|columbia)\b",
            ),
        ),
        shop=(
            "Which group?",
            "How many units?",
            "Which hospital?",
            "Do you have the doctor's requisition form?",
            "Can you bring a replacement donor?",
        ),
        budget="never",
        price="fixed",
        done="Units of that group available right now, yes or no; whether a "
        "replacement donor is needed; the processing fee; and that they are open now.",
        avoid="Minutes matter: ask availability in the first sentence, in few words. "
        "They will need the requisition form and a sample from the hospital. Never "
        "discuss price beyond noting the fee.",
        reuse=1,
    ),
    Scenario(
        "urgent-ambulance",
        "urgent",
        "An ambulance",
        words=(
            "ambulance",
            "icu ambulance",
            "oxygen ambulance",
            "patient transport",
            "emergency vehicle",
            "108",
        ),
        call="ambulance service",
        ask=(
            A(
                "Where is the pick-up, and to which hospital?",
                r"\b(from|to|at|near)\s+\w+",
            ),
            A(
                "A basic ambulance, one with oxygen, or an ICU ambulance?",
                r"\b(basic|oxygen|icu|ventilator|als|bls|normal)\b",
            ),
        ),
        shop=(
            "Pick-up from where?",
            "Going where?",
            "Is oxygen needed?",
            "Is the patient conscious?",
        ),
        budget="never",
        price="quote",
        done="Whether one is free right now, how many minutes to reach, and the charge.",
        avoid="For a life-threatening emergency the customer should also dial 108 "
        "(free): say so in the answer. Get the arrival time before the charge.",
        reuse=1,
    ),
    Scenario(
        "urgent-oxygen",
        "urgent",
        "An oxygen cylinder or concentrator, urgently",
        words=(
            "oxygen",
            "oxygen cylinder",
            "oxygen refill",
            "o2 cylinder",
            "oxygen urgently",
            "oxygen on rent",
        ),
        call="oxygen cylinder supplier",
        ask=(
            A(
                "A cylinder or a concentrator, and to rent or to refill?",
                r"\b(cylinder|concentrator|refill|rent|buy)\b",
            ),
            A("To which area?", r"\b(in|near|at|to)\s+[A-Z]"),
        ),
        shop=(
            "Cylinder or concentrator?",
            "What size?",
            "Do you have a prescription?",
            "Where to deliver?",
        ),
        budget="never",
        price="quote",
        done="Whether it is available now, how soon it can be delivered, the rent or "
        "refill charge, and the deposit.",
        avoid="Availability and delivery time first. A deposit is normal; report it.",
        reuse=2,
    ),
    Scenario(
        "urgent-pharmacy-open",
        "urgent",
        "A pharmacy open right now, late at night",
        words=(
            "24 hour pharmacy",
            "24 hours pharmacy",
            "24x7 pharmacy",
            "night pharmacy",
            "pharmacy open now",
            "medical shop open",
            "open at night",
            "midnight",
            "emergency medicine",
        ),
        call="24 hour pharmacy",
        ask=(
            A(
                "Which medicine do you need?",
                r"\b\d+\s*(mg|ml|mcg)\b",
                r"\b(dolo|crocin|paracetamol|insulin|inhaler|syrup|tablet|injection|ors)\b",
            ),
        ),
        shop=("Which medicine?", "Which strength?"),
        budget="never",
        price="fixed",
        done="Open now, yes or no; whether they have the medicine; and until when they are open.",
        avoid="Hospital pharmacies are the ones open all night. One question, quickly.",
        reuse=2,
    ),
    Scenario(
        "urgent-hospital-bed",
        "urgent",
        "A hospital bed, ICU or emergency admission",
        words=(
            "hospital bed",
            "icu bed",
            "~icu",
            "ventilator",
            "emergency ward",
            "~admission",
            "bed available",
            "nicu",
            "casualty",
            "~emergency",
        ),
        call="hospital",
        ask=(
            A(
                "Which kind of bed: general ward, ICU or ventilator?",
                r"\b(general|ward|icu|ventilator|nicu|picu|private room|emergency)\b",
            ),
            A(
                "What is the patient's condition, in a few words?",
                r"\b(accident|heart|stroke|breath\w*|fever|dengue|fracture|surgery|delivery|pregnan\w*|unconscious|bleeding)\b",
            ),
        ),
        shop=(
            "What is the patient's condition?",
            "Patient's age?",
            "Which doctor referred?",
            "Insurance or cash?",
        ),
        budget="never",
        price="quote",
        done="A bed of that kind free right now, yes or no; the deposit to admit; and "
        "who to ask for on arrival.",
        avoid="Hospital lines go through an operator: ask for the emergency or "
        "admissions desk. A clear no is useful; move to the next hospital at once.",
        reuse=1,
    ),
    Scenario(
        "urgent-last-rites",
        "urgent",
        "A hearse van, freezer box or help with last rites",
        words=(
            "hearse",
            "mortuary van",
            "freezer box",
            "dead body",
            "funeral",
            "cremation",
            "last rites",
            "antim sanskar",
            "burial",
            "mortuary",
        ),
        call="funeral services hearse van",
        ask=(
            A(
                "What is needed: a van, a freezer box, or the full arrangements?",
                r"\b(van|hearse|freezer|box|cremation|burial|full|arrangements?|priest)\b",
            ),
            A(
                "From where, and when?",
                r"\b(from|at|near|hospital|home|now|today|tomorrow|morning)\b",
            ),
        ),
        shop=("From where to where?", "When?", "Which community's rites?"),
        budget="never",
        price="quote",
        done="Available at that time, yes or no; the charge; and how soon they can come.",
        avoid="Speak gently and briefly. Don't bargain. Give the family one clear "
        "option with its time and charge.",
        reuse=2,
    ),
)
