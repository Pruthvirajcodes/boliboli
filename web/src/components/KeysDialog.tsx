import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";

const KEY = "boliboli:keys-dismissed";
const REAL = "https://pruthvii.com/wispr-scaler-hackathon";

function dismissedBefore() {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** Says, once per browser, that this copy has no keys so its calls are simulated. */
export function KeysDialog({ simulated }: { simulated: boolean }) {
  const [dismissed, setDismissed] = useState(dismissedBefore);
  const open = simulated && !dismissed;

  const close = () => {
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
            <p className="font-mono text-xs text-ink-faint">SIM mode</p>
            <h2 id="keys-title" className="mt-1 text-[15px] leading-snug font-semibold">
              API keys aren't set up here, so calls are simulated.
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-ink-soft">
              To try the real product, head over to{" "}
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
