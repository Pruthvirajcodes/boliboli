import { useCallback, useRef, useState } from "react";
import { audioContext, meter } from "./pulse";

// The browser's own speech recognition: works with no keys, so SIM mode is voice-first too.
// Live mode will stream to Wispr Flow behind the same hook.
type Recognition = {
  lang: string;
  interimResults: boolean;
  onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  onend: () => void;
  onerror: () => void;
  start: () => void;
  stop: () => void;
};

function createRecognition(): Recognition | null {
  const w = window as unknown as Record<string, (new () => Recognition) | undefined>;
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return Ctor ? new Ctor() : null;
}

/** Where the user's voice "comes from" on screen: the mic button. */
function micOrigin() {
  const r = document.querySelector("[data-mic]")?.getBoundingClientRect();
  return r ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : undefined;
}

/** Feeds the microphone's loudness to the dot grid while listening. */
async function meterMic() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const ctx = audioContext();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 512;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const stop = meter(analyser, "user", micOrigin);
  return () => {
    stop();
    stream.getTracks().forEach((t) => t.stop());
  };
}

export function useSpeech(onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [partial, setPartial] = useState("");
  const rec = useRef<Recognition | null>(null);
  const supported = typeof window !== "undefined" && createRecognition() !== null;

  const start = useCallback(() => {
    const r = createRecognition();
    if (!r) return;
    rec.current = r;
    r.lang = "en-IN";
    r.interimResults = true;
    let text = "";
    let stopMeter: (() => void) | null = null;
    let ended = false;
    meterMic().then(
      (stop) => (ended ? stop() : (stopMeter = stop)),
      () => {}, // No mic permission for metering: recognition still works, the grid just stays calm.
    );
    const finish = () => {
      ended = true;
      stopMeter?.();
      setListening(false);
      setPartial("");
    };
    r.onresult = (e) => {
      text = Array.from(e.results, (res) => res[0]?.transcript ?? "").join(" ");
      setPartial(text);
    };
    r.onend = () => {
      finish();
      if (text.trim()) onFinal(text.trim());
    };
    r.onerror = finish;
    setListening(true);
    r.start();
  }, [onFinal]);

  const stop = useCallback(() => rec.current?.stop(), []);
  return { supported, listening, partial, start, stop };
}
