import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function ClipButton({ src, label }: { src: string; label: string }) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);

  useEffect(() => () => audio.current?.pause(), []);

  function toggle() {
    if (!audio.current) {
      audio.current = new Audio(src);
      audio.current.onended = () => setPlaying(false);
    }
    if (playing) {
      audio.current.pause();
      setPlaying(false);
    } else {
      audio.current.currentTime = 0;
      void audio.current.play();
      setPlaying(true);
    }
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={playing ? `Stop ${label}` : `Play ${label}`}
      className="inline-flex h-10 items-center gap-2 rounded-full bg-ink px-4 text-sm font-semibold text-booth active:scale-95 transition"
    >
      {playing ? <Pause size={16} strokeWidth={2.5} /> : <Play size={16} strokeWidth={2.5} />}
      {playing ? "Playing" : "Hear it"}
    </button>
  );
}
