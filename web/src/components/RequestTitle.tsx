import { rewrite } from "../lib/format";
import type { Intent } from "../lib/types";

/** The request, restated cleanly, pinned to the top of the screen. */
export function RequestTitle({ intent }: { intent: Intent }) {
  return (
    <h1 className="text-left text-xl leading-snug font-bold tracking-tight text-balance">
      {rewrite(intent)}
    </h1>
  );
}
