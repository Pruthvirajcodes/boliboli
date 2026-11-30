import type { CallSummary, Language, Outcome } from "./types";

export function ago(iso: string) {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? "" : "s"} ago`;
}

/** 27 seconds as "0:27". */
export function clock(seconds: number) {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Each language in its own name, the way a shopkeeper would write it. */
export const LANGUAGE_NAME: Record<Language, string> = {
  kn: "ಕನ್ನಡ",
  hi: "हिंदी",
  ta: "தமிழ்",
  te: "తెలుగు",
  ml: "മലയാളം",
  mr: "मराठी",
  bn: "বাংলা",
  gu: "ગુજરાતી",
  pa: "ਪੰਜਾਬੀ",
  od: "ଓଡ଼ିଆ",
  en: "English",
};

const OUTCOME: Record<Outcome, string> = {
  answered: "Answered",
  callback_later: "Call back later",
  not_owner: "Owner not in",
  person_unavailable: "Person not available",
  not_available: "Not available",
  needs_info: "Needs your answer",
  wrong_number: "Wrong number",
  refused: "Didn't want to talk",
  busy: "Line busy",
  voicemail: "Voicemail",
  ivr: "Automated menu",
  no_answer: "No answer",
  failed: "Call failed",
};

/** How a call ended, in plain words: "Call back after 5 pm", "Owner not in". */
export function outcomeLabel(outcome: Outcome, summary?: CallSummary | null) {
  if (outcome === "callback_later" && summary?.callback_at) {
    return `Call back ${summary.callback_at}`;
  }
  return OUTCOME[outcome];
}

export const telLink = (phone: string) => `tel:${phone.replace(/[^\d+]/g, "")}`;

/** "+919876543210" as "+91 98765 43210"; anything else is left as it came. */
export function prettyPhone(phone: string) {
  const m = phone.replace(/[^\d+]/g, "").match(/^\+91(\d{5})(\d{5})$/);
  return m ? `+91 ${m[1]} ${m[2]}` : phone;
}
