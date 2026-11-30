import { Mic, Square } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useRef } from "react";
import { readLevels } from "../lib/pulse";

/** The mic breathes while idle, sends out rings while listening, and swells with your voice. */
export function MicButton({ listening, onClick }: { listening: boolean; onClick: () => void }) {
  const halo = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!listening) return;
    let raf = 0;
    let smooth = 0;
    const tick = () => {
      smooth += (readLevels().levels.user - smooth) * 0.3;
      if (halo.current) {
        halo.current.style.transform = `scale(${1.15 + smooth * 0.9})`;
        halo.current.style.opacity = String(0.18 + smooth * 0.4);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [listening]);

  return (
    <motion.button
      type="button"
      whileTap={{ scale: 0.93 }}
      onClick={onClick}
      aria-label={listening ? "Stop listening" : "Speak your request"}
      data-mic
      className="mic-disc relative grid size-24 place-items-center rounded-full text-white"
    >
      {listening ? (
        <>
          <span ref={halo} aria-hidden className="absolute inset-0 -z-10 rounded-full bg-brand" />
          {[0, 0.6].map((delay) => (
            <motion.span
              key={delay}
              aria-hidden
              className="absolute inset-0 rounded-full border-[3px] border-brand"
              initial={{ scale: 1, opacity: 0.9 }}
              animate={{ scale: 1.8, opacity: 0 }}
              transition={{ duration: 1.4, repeat: Infinity, delay, ease: "easeOut" }}
            />
          ))}
        </>
      ) : (
        <span aria-hidden className="breathe absolute inset-0 rounded-full border-2 border-brand" />
      )}
      {listening ? (
        <Square size={28} fill="currentColor" strokeWidth={0} />
      ) : (
        <Mic size={38} strokeWidth={2.25} />
      )}
    </motion.button>
  );
}
