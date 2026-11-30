// Letters from the scripts our agents speak, drifting up behind the page.
const GLYPHS = ["ಕ", "अ", "த", "తె", "മ", "বা", "ਪ", "ગ", "ह", "ನ", "க", "A"];

/** Slow colour washes and drifting letters: the page's resting heartbeat. */
export function Ambient() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-20 overflow-hidden">
      <div className="wash-a absolute -top-[20%] -left-[15%] size-[70vmax] rounded-full bg-[radial-gradient(closest-side,rgb(79_141_255/0.22),transparent)]" />
      <div className="wash-b absolute -right-[20%] -bottom-[25%] size-[80vmax] rounded-full bg-[radial-gradient(closest-side,rgb(120_170_255/0.2),transparent)]" />
      {GLYPHS.map((g, i) => (
        <span
          key={i}
          className="glyph absolute font-display text-brand/10 font-bold"
          style={{
            left: `${(i * 37 + 8) % 92}%`,
            top: `${(i * 53 + 18) % 85}%`,
            fontSize: `${1.6 + ((i * 7) % 5) * 0.5}rem`,
            animationDuration: `${14 + ((i * 5) % 9)}s`,
            animationDelay: `${-((i * 3.7) % 14)}s`,
          }}
        >
          {g}
        </span>
      ))}
    </div>
  );
}
