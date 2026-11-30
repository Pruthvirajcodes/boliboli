import { Sparkles } from "lucide-react";
import { rewrite } from "../lib/format";
import type { Intent } from "../lib/types";

/** The request, restated cleanly, pinned to the top of the screen. */
export function RequestTitle({ intent }: { intent: Intent }) {
  const clean = rewrite(intent);
  return (
    <div className="text-left">
      <h1 className="text-[1.6rem] leading-tight font-extrabold tracking-[-0.025em] text-balance">
        {clean}
      </h1>
      {intent.text && intent.text.toLowerCase() !== clean.toLowerCase() && (
        <p className="mt-2 flex items-start gap-1.5 text-sm text-ink-soft">
          <Sparkles size={14} className="mt-0.5 shrink-0" aria-hidden />
          <span>Tidied from “{intent.text}”</span>
        </p>
      )}
    </div>
  );
}
