import { ChevronLeft, Menu, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "wouter";
import { api } from "../lib/api";
import { clearResults } from "../lib/store";
import type { Health } from "../lib/types";

/** Back arrow on the left when there is somewhere to go back to; SIM reset and past calls on the right. */
export function TopBar({ back }: { back?: boolean }) {
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api.health().then(setHealth, () => setHealth(null));
  }, []);

  return (
    <header className="flex h-14 items-center justify-between">
      {back ? (
        <Link
          href="/"
          aria-label="Back to ask"
          className="glass -ml-1 grid size-10 place-items-center rounded-full"
        >
          <ChevronLeft size={24} strokeWidth={2.25} />
        </Link>
      ) : (
        <span />
      )}
      <div className="flex items-center gap-2">
        {health?.mode === "sim" && (
          <button
            type="button"
            onClick={() => api.resetSim().then(() => clearResults())}
            className="glass inline-flex h-9 items-center gap-1.5 rounded-full px-3 text-xs font-bold"
            title="SIM mode: scripted shops, no keys or phone credits. Tap to reset the demo."
          >
            <span className="size-1.5 rounded-full bg-brand" aria-hidden />
            SIM mode
            <RotateCcw size={12} strokeWidth={3} />
          </button>
        )}
        <button
          type="button"
          onClick={() => dispatchEvent(new Event("boliboli:menu"))}
          aria-label="Past calls"
          className="glass grid size-10 place-items-center rounded-full lg:hidden"
        >
          <Menu size={20} />
        </button>
      </div>
    </header>
  );
}
