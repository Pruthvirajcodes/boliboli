import { PlayCircle, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";

// The app in use, from 1:20 (youtube-nocookie: no tracking cookies until played)
const DEMO_VIDEO =
  "https://www.youtube-nocookie.com/embed/L3KxG6wXIHY?start=80&rel=0&playsinline=1";

/**
 * Bottom-left card: says whether calls go to the test numbers or to real shops, lets the
 * visitor switch, and shows the app demo. Open when the page loads; closing it leaves a
 * small pill that opens it again.
 */
export function CallMode({
  real,
  testNumbers,
  onChange,
}: {
  real: boolean;
  testNumbers: number;
  onChange: (real: boolean) => void;
}) {
  const [open, setOpen] = useState(true);
  const numbers = testNumbers === 1 ? "1 test number" : `${testNumbers || "our"} test numbers`;

  return (
    <div className="fixed bottom-4 left-4 z-30 max-w-[calc(100vw-2rem)]">
      <AnimatePresence mode="wait" initial={false}>
        {open ? (
          <motion.section
            key="card"
            role="dialog"
            aria-labelledby="call-mode-title"
            initial={{ opacity: 0, y: 16, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 16, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 380, damping: 32 }}
            className="w-[22rem] max-w-full overflow-hidden rounded-3xl bg-white/90 shadow-[0_24px_60px_-20px_rgb(20_27_61/0.45)] ring-1 ring-line backdrop-blur-xl"
          >
            <div className="p-5 pb-4">
              <div className="flex items-start gap-3">
                <Status real={real} />
                <div className="min-w-0 flex-1">
                  <h2 id="call-mode-title" className="text-[15px] font-semibold tracking-[-0.01em]">
                    {real ? "Real calls are on" : "Real calls are off"}
                  </h2>
                  <p className="mt-1 text-[13px] leading-relaxed text-ink-soft">
                    {real
                      ? "Your next request phones real shops found on Google Maps."
                      : `Calls go to ${numbers}, so no real shop is phoned.`}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close"
                  className="-mt-1 -mr-1 grid size-8 shrink-0 place-items-center rounded-full text-ink-faint transition hover:bg-tint hover:text-ink"
                >
                  <X size={17} />
                </button>
              </div>

              <label className="mt-4 flex cursor-pointer items-center gap-3 rounded-2xl bg-tint px-4 py-3 select-none">
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold">
                    {real ? "Calling real shops" : "Enable real calls"}
                  </span>
                  <span className="block text-[12px] text-ink-soft">
                    {real ? "Switch off to use the test numbers" : "Phone shops near you for real"}
                  </span>
                </span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={real}
                  aria-label="Call real shops"
                  onClick={() => onChange(!real)}
                  className={`relative h-7 w-12 shrink-0 rounded-full transition-colors ${real ? "bg-brand" : "bg-brand-mid"}`}
                >
                  <motion.span
                    className="absolute top-1 left-1 size-5 rounded-full bg-white shadow"
                    animate={{ x: real ? 20 : 0 }}
                    transition={{ type: "spring", stiffness: 500, damping: 32 }}
                  />
                </button>
              </label>
            </div>

            <div className="border-t border-line p-5 pt-4">
              <p className="mb-2.5 flex items-center gap-1.5 font-mono text-[11px] tracking-wide text-ink-faint uppercase">
                <PlayCircle size={13} /> Watch the app demo
              </p>
              <div className="aspect-video overflow-hidden rounded-2xl bg-paper ring-1 ring-line">
                <iframe
                  src={DEMO_VIDEO}
                  title="BoliBoli app demo"
                  loading="lazy"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                  referrerPolicy="strict-origin-when-cross-origin"
                  allowFullScreen
                  className="size-full"
                />
              </div>
            </div>
          </motion.section>
        ) : (
          <motion.button
            key="pill"
            type="button"
            onClick={() => setOpen(true)}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            className="glass flex h-11 items-center gap-2 rounded-full pr-4 pl-3 text-[13px] font-semibold active:scale-95"
          >
            <Status real={real} small />
            {real ? "Real calls on" : "Test calls"}
            <span className="hidden font-normal text-ink-faint sm:inline">· Demo</span>
          </motion.button>
        )}
      </AnimatePresence>
    </div>
  );
}

function Status({ real, small = false }: { real: boolean; small?: boolean }) {
  const size = small ? "size-2.5" : "mt-1.5 size-2.5";
  return (
    <span className={`relative grid ${size} shrink-0 place-items-center`} aria-hidden>
      {real && <span className="absolute inset-0 animate-ping rounded-full bg-win/50" />}
      <span className={`relative size-full rounded-full ${real ? "bg-win" : "bg-ink-faint"}`} />
    </span>
  );
}
