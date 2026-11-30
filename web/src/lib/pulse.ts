// A tiny bus between sound and the dot grid. Voices push a loudness level;
// discrete moments (a new line on a call) push a ripple. The grid reads both
// every frame without going through React.

export type Ripple = { x: number; y: number; strength: number; born: number };
type Source = "user" | "agent";
type Origin = { x: number; y: number };

const levels: Record<Source, number> = { user: 0, agent: 0 };
const origins: Record<Source, Origin | null> = { user: null, agent: null };
export const ripples: Ripple[] = [];
const wakers = new Set<() => void>();

const wake = () => wakers.forEach((w) => w());

// Things in progress (listening, calls running). The dot field shows only while any is on.
const active = new Set<string>();
export function setActive(key: string, on: boolean) {
  if (on) active.add(key);
  else active.delete(key);
  if (on) wake();
}
export const isActive = () => active.size > 0;

/** Loudness 0..1 for a source, glowing out from `origin` (viewport px). */
export function setLevel(source: Source, level: number, origin?: Origin) {
  levels[source] = level;
  if (origin) origins[source] = origin;
  if (level > 0.01) wake();
}

export function pulse(x: number, y: number, strength = 1) {
  ripples.push({ x, y, strength, born: performance.now() });
  if (ripples.length > 12) ripples.shift();
  wake();
}

/** Ripple from the centre of an element, or the middle of the screen. */
export function pulseFrom(el: Element | null, strength = 1) {
  const r = el?.getBoundingClientRect();
  pulse(
    r ? r.left + r.width / 2 : innerWidth / 2,
    r ? r.top + r.height / 2 : innerHeight / 2,
    strength,
  );
}

export function readLevels() {
  return { levels, origins };
}

export function onWake(fn: () => void) {
  wakers.add(fn);
  return () => void wakers.delete(fn);
}

// One AudioContext for the app; browsers cap how many you can open.
let ctx: AudioContext | null = null;
export function audioContext() {
  ctx ??= new AudioContext();
  if (ctx.state === "suspended") void ctx.resume();
  return ctx;
}

/** Streams an analyser's loudness into the bus until the returned stop is called. */
export function meter(analyser: AnalyserNode, source: Source, origin: () => Origin | undefined) {
  const buf = new Uint8Array(analyser.fftSize);
  let raf = 0;
  const tick = () => {
    analyser.getByteTimeDomainData(buf);
    let sum = 0;
    for (const v of buf) sum += ((v - 128) / 128) ** 2;
    const rms = Math.sqrt(sum / buf.length);
    setLevel(source, Math.min(1, rms * 4), origin());
    raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);
  return () => {
    cancelAnimationFrame(raf);
    setLevel(source, 0);
  };
}
