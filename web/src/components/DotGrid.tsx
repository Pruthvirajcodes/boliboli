import { useEffect, useRef } from "react";
import { isActive, onWake, readLevels, ripples } from "../lib/pulse";

const GAP = 13;
const BASE_ALPHA = 0.1;
const RIPPLE_SPEED = 0.55; // px per ms
const RIPPLE_LIFE = 1600; // ms
const RIPPLE_WIDTH = 38;
const FORM_MS = 7000; // how long each form plays
const FADE_MS = 1800; // crossfade into the next one
const FRAME_MS = 1000 / 30; // 30 fps is plenty for slow dots and easy on the machine

/** A form maps a dot (position, centre-relative polar coords, time in s) to 0..1 brightness. */
type Dot = {
  x: number;
  y: number;
  d: number;
  a: number;
  w: number;
  h: number;
  i: number;
  j: number;
};
type Form = (p: Dot, t: number) => number;

const crest = (v: number, sharp = 3) => ((v + 1) / 2) ** sharp;
const hash = (i: number, j: number) => {
  const n = Math.sin(i * 127.1 + j * 311.7) * 43758.5453;
  return n - Math.floor(n);
};

const FORMS: Form[] = [
  // Wave: a swell rolling left to right.
  (p, t) => crest(Math.sin(p.x * 0.022 + Math.sin(p.y * 0.012 + t * 0.5) * 1.4 - t * 1.6)),
  // Ripple: rings leaving the centre.
  (p, t) => crest(Math.sin(p.d * 0.045 - t * 2.2), 4),
  // Sweep: diagonal bands.
  (p, t) => crest(Math.sin((p.x + p.y) * 0.018 - t * 1.8), 5),
  // Breathe: one soft glow in the middle, in and out.
  (p, t) => Math.exp(-((p.d / (p.w * (0.45 + 0.25 * Math.sin(t * 0.9)))) ** 2)) * 0.9,
  // Spiral: three arms turning.
  (p, t) => crest(Math.sin(p.a * 3 + p.d * 0.03 - t * 1.5), 4),
  // Rain: each column drops a pulse at its own pace.
  (p, t) => {
    const speed = 0.25 + hash(p.i, 7) * 0.35;
    const head = ((t * speed + hash(p.i, 3)) % 1.3) * p.h;
    const behind = head - p.y;
    return behind > 0 && behind < 160 ? (1 - behind / 160) ** 2 : 0;
  },
  // Two voices: rings from two corners crossing each other.
  (p, t) => {
    const a = Math.sin(Math.hypot(p.x, p.y - p.h * 0.2) * 0.04 - t * 2);
    const b = Math.sin(Math.hypot(p.x - p.w, p.y - p.h * 0.8) * 0.04 - t * 2);
    return crest((a + b) / 2, 3);
  },
  // Twinkle: every dot on its own slow clock.
  (p, t) => crest(Math.sin(t * (0.8 + hash(p.i, p.j) * 1.8) + hash(p.j, p.i) * 6.28), 6),
];

/**
 * The dotted field behind every page. It is hidden while nothing is going on.
 * When someone speaks or calls are running it fades in, drifts through eight
 * forms, brightens around the voice, and ripples when a call says something.
 */
export function DotGrid() {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const el = canvas.current;
    const ctx2d = el?.getContext("2d");
    if (!el || !ctx2d) return;
    const g: CanvasRenderingContext2D = ctx2d;
    let w = 0;
    let h = 0;
    let raf = 0;
    let last = 0;
    let smooth = { user: 0, agent: 0 };
    let shown = 0; // 0 hidden, 1 fully visible; eases in and out with activity

    const resize = () => {
      const dpr = Math.min(devicePixelRatio, 2);
      w = innerWidth;
      h = innerHeight;
      el.width = w * dpr;
      el.height = h * dpr;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    function draw(now: number) {
      raf = requestAnimationFrame(draw);
      if (now - last < FRAME_MS) return;
      last = now;

      const busy =
        isActive() ||
        ripples.length > 0 ||
        readLevels().levels.user > 0.01 ||
        readLevels().levels.agent > 0.01;
      shown += ((busy ? 1 : 0) - shown) * (busy ? 0.12 : 0.06);
      if (!busy && shown < 0.01) {
        // Nothing is happening: clear the field and stop drawing until woken.
        shown = 0;
        g.clearRect(0, 0, w, h);
        cancelAnimationFrame(raf);
        raf = 0;
        return;
      }

      const { levels, origins } = readLevels();
      smooth = {
        user: smooth.user + (levels.user - smooth.user) * 0.3,
        agent: smooth.agent + (levels.agent - smooth.agent) * 0.3,
      };
      while (ripples.length && now - ripples[0].born > RIPPLE_LIFE) ripples.shift();

      const t = now / 1000;
      const slot = Math.floor(now / FORM_MS);
      const into = now - slot * FORM_MS;
      const mix = into > FORM_MS - FADE_MS ? (into - (FORM_MS - FADE_MS)) / FADE_MS : 0;
      const ease = mix * mix * (3 - 2 * mix);
      const current = FORMS[slot % FORMS.length];
      const next = FORMS[(slot + 1) % FORMS.length];
      // The ambient form steps back while someone is speaking, so the voice reads clearly.
      const ambient = 0.5 * (1 - Math.min(1, (smooth.user + smooth.agent) * 1.5) * 0.6);

      const glows = (["user", "agent"] as const)
        .filter((s) => smooth[s] > 0.01)
        .map((s) => ({ x: origins[s]?.x ?? w / 2, y: origins[s]?.y ?? h / 2, level: smooth[s] }));

      g.clearRect(0, 0, w, h);
      g.fillStyle = "#2f66f6";
      const ox = (w % GAP) / 2;
      const oy = (h % GAP) / 2;
      const p: Dot = { x: 0, y: 0, d: 0, a: 0, w, h, i: 0, j: 0 };
      for (let y = oy, j = 0; y <= h; y += GAP, j++) {
        for (let x = ox, i = 0; x <= w; x += GAP, i++) {
          p.x = x;
          p.y = y;
          p.i = i;
          p.j = j;
          p.d = Math.hypot(x - w / 2, y - h / 2);
          p.a = Math.atan2(y - h / 2, x - w / 2);
          let energy = current(p, t) * (1 - ease) * ambient;
          if (ease > 0) energy += next(p, t) * ease * ambient;

          for (const glow of glows) {
            const d = Math.hypot(x - glow.x, y - glow.y);
            const reach = 90 + glow.level * 420;
            if (d < reach) energy += glow.level * (1 - d / reach) ** 2 * 1.6;
          }
          for (const r of ripples) {
            const age = now - r.born;
            const d = Math.hypot(x - r.x, y - r.y);
            const band = Math.exp(-(((d - age * RIPPLE_SPEED) / RIPPLE_WIDTH) ** 2));
            energy += band * r.strength * (1 - age / RIPPLE_LIFE);
          }
          energy = Math.min(1, energy);
          g.globalAlpha = (BASE_ALPHA + energy * 0.42) * shown;
          const r = 0.7 + energy * 1.0;
          if (energy < 0.08) {
            g.fillRect(x - r, y - r, r * 2, r * 2); // tiny square reads as a dot and is far cheaper
          } else {
            g.beginPath();
            g.arc(x, y, r, 0, Math.PI * 2);
            g.fill();
          }
        }
      }
      g.globalAlpha = 1;
    }

    resize();
    addEventListener("resize", resize);
    const off = onWake(() => {
      if (!raf) raf = requestAnimationFrame(draw);
    });
    return () => {
      cancelAnimationFrame(raf);
      removeEventListener("resize", resize);
      off();
    };
  }, []);

  return (
    <canvas
      ref={canvas}
      aria-hidden
      className="pointer-events-none fixed inset-0 -z-10 size-full"
    />
  );
}
