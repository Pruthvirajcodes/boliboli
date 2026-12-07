import type { Shop, ThreadEvent } from "./types";

// Demo mode: a rehearsed run for showing the app without phoning anyone. Open the app
// once with ?demo to turn it on (?demo=off turns it off). Your voice is still
// transcribed for real; the questions, the calls and what the shops say are scripted,
// and the thread says so. Phone numbers are blurred on screen.

const KEY = "boliboli:demo";

function readFlag() {
  try {
    const asked = new URLSearchParams(location.search).get("demo");
    if (asked !== null) {
      if (asked === "off") localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, "1");
    }
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export const DEMO = typeof window !== "undefined" && readFlag();
if (DEMO) document.documentElement.classList.add("demo");

export const isDemoThread = (id: string) => id.startsWith("demo-");

// Who gets "phoned". The first two never pick up; the third answers.
const SHOPS = [
  { name: "Shree Sai Properties", phone: "+919822045317" },
  { name: "Mahalaxmi Rentals", phone: "+919764118203" },
  { name: "Deshmukh Homes", phone: "+919890361742" },
];

type Listener = (event: ThreadEvent) => void;
type Run = {
  events: ThreadEvent[];
  listeners: Set<Listener>;
  timers: number[];
  turn: number;
  busy: boolean;
  first: string;
};
const runs = new Map<string, Run>();

function emit(run: Run, event: ThreadEvent) {
  run.events.push(event);
  run.listeners.forEach((l) => l(event));
}

/** Plays `steps` on the thread, each at its own time (seconds from now). */
function play(run: Run, steps: [number, ThreadEvent][]) {
  run.busy = true;
  for (const [at, event] of steps) {
    run.timers.push(
      window.setTimeout(() => {
        emit(run, event);
        if (event.type === "done") run.busy = false;
      }, at * 1000),
    );
  }
}

/** The words worth underlining in what the customer said. */
function emphasisOf(text: string) {
  const found = [
    ...text.matchAll(/\b\d+\s?BHK(?:\s+(?:house|flat|home))?/gi),
    ...text.matchAll(/\b\d+(?:,\d{3})*\s?k\b|\b\d{4,6}\b/gi),
    ...text.matchAll(/\b(?:semi[- ]furnished|fully furnished|furnished|unfurnished|empty)\b/gi),
    ...text.matchAll(/\b(?:for me alone|family|bachelors?|alone)\b/gi),
    ...text.matchAll(/(?<=\b(?:in|near|at)\s)[A-Z][a-z]+/g),
  ];
  return [...new Set(found.map((m) => m[0]))];
}

/** What the request is about, read loosely from the first message. */
function briefOf(text: string) {
  const place = text.match(/\b(?:in|near|at)\s+([A-Z][a-z]+)/)?.[1] ?? "your area";
  const bhk = Number(text.match(/(\d+)\s?BHK/i)?.[1] ?? 2);
  const k = text.match(/(\d+)\s?k\b/i);
  const plain = text.match(/\b(\d{4,6})\b/);
  const budget = k ? Number(k[1]) * 1000 : plain ? Number(plain[1]) : 15000;
  return { place, bhk, budget, rent: Math.max(3000, budget - 1000) };
}

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

function ask(run: Run, text: string) {
  const turn = ++run.turn;
  const { bhk } = briefOf(text);
  play(run, [
    [0, { type: "user", turn, text }],
    [0.9, { type: "understood", turn, title: `${bhk} BHK house`, emphasis: emphasisOf(text) }],
    [
      2.4,
      {
        type: "master",
        turn,
        kind: "question",
        text: "Before I call:",
        questions: [
          "Is the house furnished, semi-furnished, or empty?",
          "Is it for a family or for bachelors?",
        ],
      },
    ],
    [2.5, { type: "done", turn, waiting: true }],
  ]);
}

function call(run: Run, text: string) {
  const turn = ++run.turn;
  const { place, bhk, budget, rent } = briefOf(run.first);
  const shops: Shop[] = SHOPS.map((s, i) => ({
    id: `demo-shop-${i}`,
    name: s.name,
    phone: s.phone,
    area: place,
    language: "hi",
    source: "maps",
  }));
  const ids = shops.map((_, i) => `${turn}-${i}`);
  const [quiet1, quiet2, friend] = ids;

  const talk: ["agent" | "vendor", string, string][] = [
    [
      "agent",
      `नमस्ते, मैं boliboli से बोल रही हूँ, एक ग्राहक की तरफ़ से। क्या आपके पास ${place} में ${bhk} BHK घर किराए पर है?`,
      `Hello, I'm calling from boliboli for a customer. Do you have a ${bhk} BHK house for rent in ${place}?`,
    ],
    ["vendor", "हाँ जी, एक है, मेन रोड के पास।", "Yes, there is one, near the main road."],
    [
      "agent",
      `किराया कितना है? ग्राहक का बजट ${inr(budget)} तक है।`,
      `What is the rent? The customer's budget is up to ${inr(budget)}.`,
    ],
    [
      "vendor",
      `${inr(rent)} महीना, और दो महीने का डिपॉज़िट।`,
      `${inr(rent)} a month, and two months' deposit.`,
    ],
    [
      "agent",
      "घर फ़र्निश्ड है या ख़ाली? और अकेले रहने वाले को देंगे?",
      "Is it furnished or empty? And will you rent to someone living alone?",
    ],
    [
      "vendor",
      "सेमी-फ़र्निश्ड है, पंखे और अलमारी लगे हैं। अकेले के लिए कोई दिक़्क़त नहीं।",
      "Semi-furnished, with fans and wardrobes. No problem for one person.",
    ],
    ["agent", "बढ़िया। ग्राहक कब देखने आ सकते हैं?", "Good. When can the customer come and see it?"],
    ["vendor", "कल शाम पाँच बजे के बाद आ जाइए।", "Come tomorrow after 5 pm."],
    ["agent", "ठीक है, धन्यवाद। मैं उन्हें बता देती हूँ।", "Okay, thank you. I'll let them know."],
  ];

  const steps: [number, ThreadEvent][] = [
    [0, { type: "user", turn, text }],
    [0.9, { type: "understood", turn, title: "", emphasis: emphasisOf(text) }],
    [
      3.2,
      {
        type: "master",
        turn,
        kind: "thinking",
        text: `Found 3 house for rent places near ${place} on Google Maps. Demo mode: these calls are scripted.`,
        questions: [],
      },
    ],
    [4.2, { type: "round_started", turn, round: 1, calls: 3 }],
    ...shops.map((shop, i): [number, ThreadEvent] => [
      4.3 + i * 0.5,
      { type: "call_started", call_id: ids[i], shop, turn, round: 1, callback: false },
    ]),
    [10.5, { type: "call_connected", call_id: friend }],
  ];

  // Each line is heard first in the shop's language, then again with its English.
  let at = 11.5;
  talk.forEach(([speaker, said, said_en], n) => {
    const base = { type: "line" as const, call_id: friend, speaker, n };
    steps.push([at, { ...base, said, said_en: said }]);
    steps.push([at + 1.1, { ...base, said, said_en }]);
    at += 2.6 + said.length / 28;
  });
  const seconds = Math.round(at - 10.5);

  const noAnswer = (id: string, when: number) => {
    steps.push([when, { type: "call_ended", call_id: id, outcome: "no_answer", seconds: null }]);
    steps.push([
      when + 0.1,
      {
        type: "call_summary",
        call_id: id,
        summary: { outcome: "no_answer", headline: "Rang out, nobody picked up.", details: [] },
      },
    ]);
  };
  noAnswer(quiet1, 24);
  noAnswer(quiet2, 29);

  const chip = { kind: "price" as const, label: `${inr(rent)}/mo` };
  const headline = `${bhk} BHK, semi-furnished, ${inr(rent)} a month. Visit tomorrow after 5 pm.`;
  steps.push(
    [at, { type: "call_ended", call_id: friend, outcome: "answered", seconds }],
    [
      at + 2.2,
      {
        type: "call_summary",
        call_id: friend,
        summary: {
          outcome: "answered",
          headline,
          details: [
            `Rent ${inr(rent)} a month`,
            "Deposit: two months",
            "Semi-furnished: fans and wardrobes",
            "Fine for one person",
            "Visit tomorrow after 5 pm",
          ],
          chip,
          price: { amount: rent, unit: "month" },
        },
      },
    ],
    [
      at + 4.6,
      {
        type: "answer",
        turn,
        lead: `${shops[2].name} has a ${bhk} BHK house in ${place} for ${inr(rent)} a month. The other two didn't pick up.`,
        recommendation: {
          ref: friend,
          shop_name: shops[2].name,
          reason: `semi-furnished, fine for one person, and inside your ${inr(budget)} budget. You can see it tomorrow after 5 pm.`,
        },
        items: [
          {
            ref: friend,
            shop_name: shops[2].name,
            phone: shops[2].phone,
            outcome: "answered",
            headline,
            lines: ["Deposit: two months"],
            chip,
          },
          ...[0, 1].map((i) => ({
            ref: ids[i],
            shop_name: shops[i].name,
            phone: shops[i].phone,
            outcome: "no_answer" as const,
            headline: "Rang out, nobody picked up.",
            lines: [],
          })),
        ],
        note: null,
      },
    ],
    [at + 4.7, { type: "done", turn, waiting: false }],
  );
  play(run, steps);
}

export const demo = {
  createThread(text: string) {
    const id = `demo-${Date.now().toString(36)}`;
    const run: Run = {
      events: [],
      listeners: new Set(),
      timers: [],
      turn: 0,
      busy: false,
      first: text,
    };
    runs.set(id, run);
    ask(run, text);
    return { thread_id: id };
  },
  /** False when this device no longer has the thread (the page was reloaded). */
  postMessage(id: string, text: string) {
    const run = runs.get(id);
    if (!run || run.busy) return false;
    // The first reply answers the questions; anything after that asks the shops again.
    call(run, text);
    return true;
  },
  stop(id: string) {
    const run = runs.get(id);
    if (!run?.busy) return;
    run.timers.forEach(clearTimeout);
    run.timers = [];
    run.busy = false;
    for (const e of [...run.events]) {
      if (e.type !== "call_started") continue;
      const ended = run.events.some((x) => x.type === "call_ended" && x.call_id === e.call_id);
      if (!ended) {
        emit(run, {
          type: "call_ended",
          call_id: e.call_id,
          outcome: "failed",
          reason: "Stopped.",
          seconds: null,
        });
      }
    }
    emit(run, { type: "done", turn: run.turn, waiting: false });
  },
  stream(id: string, onEvent: Listener, onNotFound: () => void) {
    const run = runs.get(id);
    if (!run) {
      queueMicrotask(onNotFound);
      return () => {};
    }
    run.events.forEach(onEvent);
    run.listeners.add(onEvent);
    return () => void run.listeners.delete(onEvent);
  },
};
