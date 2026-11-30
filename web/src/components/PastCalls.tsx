import { MessagesSquare, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Link, useRoute } from "wouter";
import { ago } from "../lib/format";
import { usePast } from "../lib/history";

function List({ onPick }: { onPick?: () => void }) {
  const past = usePast();
  const [, params] = useRoute("/t/:id");

  if (!past.length) {
    return (
      <div className="mt-10 px-2 text-center text-sm text-ink-soft">
        <MessagesSquare size={22} className="mx-auto mb-3 text-brand" />
        Nothing yet. Ask for something and the chat, with every call we make, is kept here.
      </div>
    );
  }
  return (
    <ul className="mt-2">
      {past.map((p) => (
        <li key={p.id} className="border-t border-line">
          <Link
            href={`/t/${p.id}`}
            onClick={onPick}
            className={`-mx-2 block rounded-lg px-2 py-3 transition hover:bg-tint ${params?.id === p.id ? "bg-tint" : ""}`}
          >
            <p className="line-clamp-2 text-[14.5px] leading-snug font-medium">{p.title}</p>
            <p className="mt-1 flex items-baseline justify-between gap-3 text-[12.5px] text-ink-faint">
              <span className="line-clamp-2 min-w-0 text-ink-soft">
                {p.lead ?? "No answer yet"}
              </span>
              <span className="shrink-0 font-mono text-[11.5px]">{ago(p.at)}</span>
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Past chats: a fixed column on wide screens, a drawer behind the history button on small ones. */
export function PastCalls({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <>
      <aside className="fixed inset-y-0 right-0 hidden w-80 overflow-y-auto border-l border-line bg-[#fbfcfd] px-5 py-4 lg:block">
        <h2 className="flex h-10 items-center text-[15px] font-semibold">Past chats</h2>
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
              aria-label="Past chats"
              className="fixed inset-y-0 right-0 z-40 w-[min(21rem,86vw)] overflow-y-auto bg-[#fbfcfd] px-5 pt-[max(0.5rem,env(safe-area-inset-top))] pb-6 shadow-2xl lg:hidden"
              initial={{ x: "100%" }}
              animate={{ x: 0 }}
              exit={{ x: "100%" }}
              transition={{ type: "spring", stiffness: 380, damping: 38 }}
            >
              <div className="flex h-12 items-center justify-between">
                <h2 className="text-[15px] font-semibold">Past chats</h2>
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="Close past chats"
                  className="-mr-2 grid size-10 place-items-center rounded-full text-ink-soft"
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
