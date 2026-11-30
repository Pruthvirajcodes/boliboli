import { History, Languages, Plus } from "lucide-react";
import { Link } from "wouter";

/**
 * The brand on the left. On a thread: "New chat" and the English/Original switch for
 * transcripts. Always: past chats.
 */
export function TopBar({
  thread,
}: {
  thread?: { original: boolean; onOriginal: (on: boolean) => void };
}) {
  return (
    <header className="flex h-14 items-center justify-between gap-2">
      <Link href="/" className="text-[17px] font-semibold tracking-[-0.03em]" aria-label="boliboli">
        boli<span className="text-brand">boli</span>
      </Link>
      <div className="flex items-center gap-1">
        {thread && (
          <>
            <button
              type="button"
              onClick={() => thread.onOriginal(!thread.original)}
              aria-pressed={thread.original}
              title="Show transcripts in the language they were spoken in"
              className={`inline-flex h-9 items-center gap-1.5 rounded-[10px] px-2.5 text-[13px] font-medium transition ${thread.original ? "bg-tint text-brand" : "text-ink-soft hover:bg-paper"}`}
            >
              <Languages size={16} />
              Original
            </button>
            <Link
              href="/"
              className="inline-flex h-9 items-center gap-1 rounded-[10px] bg-ink px-3 text-[13px] font-medium text-white"
            >
              <Plus size={15} strokeWidth={2.5} />
              New chat
            </Link>
          </>
        )}
        <button
          type="button"
          onClick={() => dispatchEvent(new Event("boliboli:menu"))}
          aria-label="Past chats"
          className="grid size-9 place-items-center rounded-[10px] text-ink-soft hover:bg-paper lg:hidden"
        >
          <History size={18} />
        </button>
      </div>
    </header>
  );
}
