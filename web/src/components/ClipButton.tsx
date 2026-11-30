import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { audioContext, meter } from "../lib/pulse";

/** Plays a vendor's clip; its sound lights up the dot grid around the button. */
export function ClipButton({ src, label, light }: { src: string; label: string; light?: boolean }) {
  const button = useRef<HTMLButtonElement>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const stopMeter = useRef<(() => void) | null>(null);
  const [playing, setPlaying] = useState(false);

  useEffect(
    () => () => {
      audio.current?.pause();
      stopMeter.current?.();
    },
    [],
  );

  function ensureAudio() {
    if (audio.current) return audio.current;
    const a = new Audio(src);
    audio.current = a;
    a.onended = () => {
      setPlaying(false);
      stopMeter.current?.();
    };
    try {
      const ctx = audioContext();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      ctx.createMediaElementSource(a).connect(analyser);
      analyser.connect(ctx.destination);
      a.addEventListener("play", () => {
        stopMeter.current?.();
        stopMeter.current = meter(analyser, "agent", () => {
          const r = button.current?.getBoundingClientRect();
          return r ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : undefined;
        });
      });
    } catch {
      // Web Audio unavailable: the clip still plays, without the grid glow.
    }
    return a;
  }

  function toggle() {
    const a = ensureAudio();
    if (playing) {
      a.pause();
      stopMeter.current?.();
      setPlaying(false);
    } else {
      a.currentTime = 0;
      void a.play();
      setPlaying(true);
    }
  }

  return (
    <button
      ref={button}
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        toggle();
      }}
      aria-label={playing ? `Stop ${label}` : `Play ${label}`}
      className={`inline-flex h-10 shrink-0 items-center gap-2 whitespace-nowrap rounded-full px-4 text-sm font-semibold active:scale-95 transition ${light ? "bg-white text-brand-deep" : "bg-brand text-white"}`}
    >
      {playing ? <Pause size={16} strokeWidth={2.5} /> : <Play size={16} strokeWidth={2.5} />}
      {playing ? "Playing" : "Hear it"}
    </button>
  );
}
