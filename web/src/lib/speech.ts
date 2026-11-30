import { useCallback, useRef, useState } from "react";
import { api } from "./api";
import { audioContext, meter } from "./pulse";

// Two ways to hear the customer:
// - Sarvam (when the API has its key): we record, then Sarvam transcribes it in whichever
//   Indian language was spoken. No words appear until it's done.
// - The browser's own recognition otherwise: words appear as they're said, English only.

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

/** Feeds the microphone's loudness to the dot grid; returns the analyser and a stop. */
function meterStream(stream: MediaStream) {
  const ctx = audioContext();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 512;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const stop = meter(analyser, "user", micOrigin);
  return { analyser, stop };
}

const SAMPLE_RATE = 16000;
const QUIET_RMS = 0.02; // below this is silence
const QUIET_FOR_MS = 1600; // stop this long after the speaker goes quiet
const MAX_MS = 30000; // Sarvam's limit for one request

/** Any recorded audio as 16 kHz mono 16-bit WAV, which Sarvam always accepts. */
async function toWav(blob: Blob) {
  const decoded = await audioContext().decodeAudioData(await blob.arrayBuffer());
  const frames = Math.ceil(decoded.duration * SAMPLE_RATE);
  const offline = new OfflineAudioContext(1, frames, SAMPLE_RATE);
  const source = offline.createBufferSource();
  source.buffer = decoded;
  source.connect(offline.destination);
  source.start();
  const pcm = (await offline.startRendering()).getChannelData(0);

  const view = new DataView(new ArrayBuffer(44 + pcm.length * 2));
  const text = (at: number, ascii: string) => {
    for (let i = 0; i < ascii.length; i++) view.setUint8(at + i, ascii.charCodeAt(i));
  };
  text(0, "RIFF");
  view.setUint32(4, 36 + pcm.length * 2, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, pcm.length * 2, true);
  pcm.forEach((v, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 0x7fff, true));
  return new Blob([view], { type: "audio/wav" });
}

export type SpeechState = "idle" | "listening" | "hearing";

/**
 * Hears one spoken request. `server` says whether the API can transcribe it (Sarvam);
 * `onError` gets a sentence to show when something went wrong.
 */
export function useSpeech(
  onFinal: (text: string) => void,
  { server, onError }: { server: boolean; onError: (message: string) => void },
) {
  const [state, setState] = useState<SpeechState>("idle");
  const [partial, setPartial] = useState("");
  const stopRef = useRef<(() => void) | null>(null);
  const supported =
    typeof window !== "undefined" &&
    (server ? typeof MediaRecorder !== "undefined" : createRecognition() !== null);

  const startServer = useCallback(async () => {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onError("boliboli needs the microphone. Allow it, or type instead.");
      return;
    }
    const { analyser, stop: stopMeter } = meterStream(stream);
    const recorder = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);

    // Stop by itself once the speaker has said something and gone quiet.
    const buf = new Uint8Array(analyser.fftSize);
    const started = performance.now();
    let spoke = false;
    let quietSince = started;
    const watch = window.setInterval(() => {
      analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += ((v - 128) / 128) ** 2;
      const now = performance.now();
      if (Math.sqrt(sum / buf.length) > QUIET_RMS) {
        spoke = true;
        quietSince = now;
      }
      if ((spoke && now - quietSince > QUIET_FOR_MS) || now - started > MAX_MS) stop();
    }, 100);

    const stop = () => {
      if (recorder.state !== "inactive") recorder.stop();
    };
    stopRef.current = stop;

    recorder.onstop = async () => {
      window.clearInterval(watch);
      stopMeter();
      stream.getTracks().forEach((t) => t.stop());
      stopRef.current = null;
      if (!spoke) {
        setState("idle");
        onError("Didn't hear anything. Tap the mic and speak.");
        return;
      }
      setState("hearing");
      try {
        const wav = await toWav(new Blob(chunks, { type: recorder.mimeType }));
        const { text } = await api.transcribe(wav);
        setState("idle");
        if (text.trim()) onFinal(text.trim());
        else onError("Couldn't make that out. Try again, a little closer.");
      } catch {
        setState("idle");
        onError("Couldn't hear that. Try again, or type instead.");
      }
    };
    setState("listening");
    recorder.start();
  }, [onFinal, onError]);

  const startBrowser = useCallback(() => {
    const r = createRecognition();
    if (!r) return;
    r.lang = "en-IN";
    r.interimResults = true;
    let text = "";
    let stopMeter: (() => void) | null = null;
    let ended = false;
    navigator.mediaDevices.getUserMedia({ audio: true }).then(
      (stream) => {
        const m = meterStream(stream);
        const stop = () => {
          m.stop();
          stream.getTracks().forEach((t) => t.stop());
        };
        if (ended) stop();
        else stopMeter = stop;
      },
      () => {}, // No mic permission for metering: recognition still works, the grid stays calm.
    );
    const finish = () => {
      ended = true;
      stopMeter?.();
      stopRef.current = null;
      setState("idle");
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
    r.onerror = () => {
      finish();
      onError("Speech recognition isn't available here. Type instead.");
    };
    stopRef.current = () => r.stop();
    setState("listening");
    r.start();
  }, [onFinal, onError]);

  const start = useCallback(
    () => void (server ? startServer() : startBrowser()),
    [server, startServer, startBrowser],
  );
  const stop = useCallback(() => stopRef.current?.(), []);
  return { supported, state, listening: state === "listening", partial, start, stop };
}
