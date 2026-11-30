import { useCallback, useRef, useState } from "react";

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
    r.onresult = (e) => {
      text = Array.from(e.results, (res) => res[0]?.transcript ?? "").join(" ");
      setPartial(text);
    };
    r.onend = () => {
      setListening(false);
      setPartial("");
      if (text.trim()) onFinal(text.trim());
    };
    r.onerror = () => setListening(false);
    setListening(true);
    r.start();
  }, [onFinal]);

  const stop = useCallback(() => rec.current?.stop(), []);
  return { supported, listening, partial, start, stop };
}
