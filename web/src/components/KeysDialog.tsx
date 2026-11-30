import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { useLocation } from "wouter";
import { api } from "../lib/api";

const KEY = "boliboli:keys-dismissed";
const REAL = "https://pruthvii.com/wispr-scaler-hackathon";

function dismissedBefore() {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * Says that this copy has no API keys and where the live product is. It opens by
 * itself on the home screen, once per browser, and again whenever a request is
 * refused for missing keys (the "boliboli:keys" event).
 */
export function KeysDialog() {
  const [location] = useLocation();
  const [missing, setMissing] = useState(false);
  const [dismissed, setDismissed] = useState(dismissedBefore);
  const [asked, setAsked] = useState(false); // a request was just refused
  const open = asked || (missing && !dismissed && location === "/");

  useEffect(() => {
    api.health().then(
      (h) => setMissing(!h.ready),
      () => setMissing(false), // no API at all is a different problem, said elsewhere
    );
    const reopen = () => setAsked(true);
    addEventListener("boliboli:keys", reopen);
    return () => removeEventListener("boliboli:keys", reopen);
  }, []);

  const close = () => {
    setAsked(false);
    setDismissed(true);
    try {
      localStorage.setItem(KEY, "1");
    } catch {
      // Storage blocked: it stays closed for this visit.
    }
  };

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 grid place-items-center bg-ink/25 px-5"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={close}
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-labelledby="keys-title"
            className="relative w-full max-w-sm rounded-2xl bg-white p-5 pr-12 shadow-2xl ring-1 ring-line"
            initial={{ y: 12, scale: 0.97 }}
            animate={{ y: 0, scale: 1 }}
            exit={{ y: 12, scale: 0.97 }}
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={close}
              aria-label="Close"
              autoFocus
              className="absolute top-2.5 right-2.5 grid size-9 place-items-center rounded-full text-ink-soft hover:bg-paper"
            >
              <X size={18} />
            </button>
            <h2 id="keys-title" className="text-[15px] leading-snug font-semibold">
              API keys aren't set up here.
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-ink-soft">
              To try the live product, head over to{" "}
              <a
                href={REAL}
                target="_blank"
                rel="noopener"
                className="font-medium text-brand underline underline-offset-2"
              >
                pruthvii.com/wispr-scaler-hackathon
              </a>
            </p>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
