import { PhoneCall, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Link, useRoute } from "wouter";
import { ago, rewrite, rupees } from "../lib/format";
import { usePast } from "../lib/history";

function List({ onPick }: { onPick?: () => void }) {
  const past = usePast();
  const [, params] = useRoute("/s/:id");

  if (!past.length) {
    return (
      <div className="mt-10 px-2 text-center text-sm text-ink-soft">
        <PhoneCall size={22} className="mx-auto mb-3 text-brand" />
        Nothing yet. Ask for something and the calls we make will be kept here.
      </div>
    );
  }
  return (
    <ul className="mt-4 space-y-1.5">
      {past.map((p) => (
        <li key={p.id}>
          <Link
            href={`/s/${p.id}`}
            onClick={onPick}
            className={`block rounded-2xl px-3 py-3 transition hover:bg-brand-soft ${params?.id === p.id ? "bg-brand-soft" : ""}`}
          >
            <p className="line-clamp-2 text-sm leading-snug font-semibold">{rewrite(p.intent)}</p>
            <p className="mt-1 flex items-center justify-between gap-2 text-xs text-ink-soft">
              <span className="truncate">
                {p.best ? (
                  <>
                    <strong className="font-bold text-ink">{rupees(p.best.amount)}</strong> at{" "}
                    {p.best.shop}
                  </>
                ) : (
                  "No price found"
                )}
              </span>
              <span className="shrink-0">{ago(p.at)}</span>
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Past calls: a fixed column on wide screens, a drawer behind the menu button on small ones. */
export function PastCalls({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <>
      <aside className="fixed inset-y-0 right-0 hidden w-80 overflow-y-auto border-l border-line bg-white/70 px-4 py-5 backdrop-blur lg:block">
        <h2 className="px-3 text-sm font-bold">Past calls</h2>
        <List />
      </aside>

      <AnimatePresence>
        {open && (
          <>
            <motion.div
              className="fixed inset-0 z-30 bg-ink/25 lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={onClose}
            />
            <motion.aside
              role="dialog"
              aria-label="Past calls"
              className="fixed inset-y-0 right-0 z-40 w-[min(20rem,88vw)] overflow-y-auto bg-white px-4 pt-[max(1rem,env(safe-area-inset-top))] pb-6 shadow-2xl lg:hidden"
              initial={{ x: "100%" }}
              animate={{ x: 0 }}
              exit={{ x: "100%" }}
              transition={{ type: "spring", stiffness: 380, damping: 38 }}
            >
              <div className="flex items-center justify-between">
                <h2 className="px-3 text-sm font-bold">Past calls</h2>
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="Close past calls"
                  className="grid size-10 place-items-center rounded-full text-ink-soft"
                >
                  <X size={20} />
                </button>
              </div>
              <List onPick={onClose} />
            </motion.aside>
          </>
        )}
      </AnimatePresence>
    </>
  );
}
