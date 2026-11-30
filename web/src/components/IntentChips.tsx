import { X } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { rupees } from "../lib/format";
import type { Intent } from "../lib/types";

const CANCEL_WINDOW_MS = 3000;
const CATEGORY = { pg: "Single room", medicine: "Medicine stock", lab: "Lab slot" } as const;

/** Editable chips with a 3-second window to cancel before any call goes out. */
export function IntentChips({
  intent,
  onChange,
  onConfirm,
  onCancel,
}: {
  intent: Intent;
  onChange: (intent: Intent) => void;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const [editingBudget, setEditingBudget] = useState(false);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused) return;
    const timer = setTimeout(onConfirm, CANCEL_WINDOW_MS);
    return () => clearTimeout(timer);
  }, [paused, onConfirm]);

  const chip =
    "inline-flex h-9 items-center gap-1.5 rounded-full bg-ink px-3.5 text-sm font-semibold text-booth";
  const needs = intent.needs ?? [];

  return (
    <section aria-label="What we heard" className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <span className={chip}>{intent.area}</span>
        <span className={chip}>{CATEGORY[intent.category]}</span>
        {editingBudget ? (
          <input
            autoFocus
            inputMode="numeric"
            defaultValue={intent.budget ?? ""}
            aria-label="Budget in rupees"
            className="h-9 w-28 rounded-full border-2 border-ink bg-white px-3 text-sm font-semibold"
            onBlur={(e) => {
              const budget = Number(e.target.value.replace(/\D/g, "")) || null;
              onChange({ ...intent, budget });
              setEditingBudget(false);
            }}
          />
        ) : (
          <button
            type="button"
            className={chip}
            onClick={() => {
              setPaused(true);
              setEditingBudget(true);
            }}
          >
            {intent.budget ? `≤ ${rupees(intent.budget)}` : "Any budget"}
          </button>
        )}
        {needs.map((need) => (
          <button
            key={need}
            type="button"
            className={chip}
            aria-label={`Remove ${need}`}
            onClick={() => {
              setPaused(true);
              onChange({ ...intent, needs: needs.filter((n) => n !== need) });
            }}
          >
            {need} <X size={14} strokeWidth={3} />
          </button>
        ))}
      </div>

      <div className="flex items-center gap-3">
        {paused ? (
          <button
            type="button"
            onClick={onConfirm}
            className="h-11 flex-1 rounded-full bg-ink text-sm font-semibold text-booth"
          >
            Call shops
          </button>
        ) : (
          <div className="relative h-11 flex-1 overflow-hidden rounded-full bg-ink/10">
            <motion.div
              className="absolute inset-y-0 left-0 bg-booth"
              initial={{ width: "0%" }}
              animate={{ width: "100%" }}
              transition={{ duration: CANCEL_WINDOW_MS / 1000, ease: "linear" }}
            />
            <span className="relative flex h-full items-center justify-center text-sm font-semibold text-ink">
              Calling shops in 3 seconds
            </span>
          </div>
        )}
        <button
          type="button"
          onClick={onCancel}
          className="h-11 rounded-full border-2 border-ink px-5 text-sm font-semibold"
        >
          Cancel
        </button>
      </div>
    </section>
  );
}
