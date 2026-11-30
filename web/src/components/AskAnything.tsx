import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";

// "Ask anything" in the languages people speak around Bengaluru.
const PHRASES = [
  { text: "Ask anything", lang: "en" },
  { text: "ಏನು ಬೇಕಾದರೂ ಕೇಳಿ", lang: "kn" },
  { text: "कुछ भी पूछिए", lang: "hi" },
  { text: "எதையும் கேளுங்கள்", lang: "ta" },
  { text: "ఏదైనా అడగండి", lang: "te" },
  { text: "എന്തും ചോദിക്കൂ", lang: "ml" },
  { text: "যা খুশি জিজ্ঞেস করুন", lang: "bn" },
] as const;

const HOLD_MS = 2600;

/**
 * The headline cycles through languages word by word. Words, not letters, so
 * Indic conjuncts are never split apart mid-shape.
 */
export function AskAnything() {
  const [i, setI] = useState(0);
  const reduced = useReducedMotion();
  const phrase = PHRASES[i];

  useEffect(() => {
    const t = setInterval(() => setI((n) => (n + 1) % PHRASES.length), HOLD_MS);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="flex flex-col items-center">
      <h1 className="sr-only">Ask anything</h1>
      <div aria-hidden className="relative grid h-[8.5rem] w-full place-items-center">
        <AnimatePresence mode="wait" initial={false}>
          <motion.p
            key={phrase.lang}
            lang={phrase.lang}
            className="flex flex-wrap justify-center gap-x-[0.28em] px-2 font-display text-[3.4rem] leading-[1.02] font-bold tracking-[-0.01em] text-balance"
            exit={{ opacity: 0, y: reduced ? 0 : -18, filter: "blur(8px)" }}
            transition={{ duration: 0.35, ease: [0.4, 0, 1, 1] }}
          >
            {phrase.text.split(" ").map((word, w) => (
              <motion.span
                key={w}
                className="inline-block"
                initial={{ opacity: 0, y: reduced ? 0 : 26, filter: "blur(10px)" }}
                animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                transition={{ duration: 0.6, delay: w * 0.09, ease: [0.16, 1, 0.3, 1] }}
              >
                {word}
              </motion.span>
            ))}
          </motion.p>
        </AnimatePresence>
      </div>
      <div className="mt-3 flex items-center gap-1.5" aria-hidden>
        {PHRASES.map((p, n) => (
          <span
            key={p.lang}
            className={`h-1.5 rounded-full transition-all duration-500 ${n === i ? "w-5 bg-brand" : "w-1.5 bg-ink/15"}`}
          />
        ))}
      </div>
    </div>
  );
}
