import { animate, motion, useMotionValue, useTransform } from "motion/react";
import { useEffect } from "react";
import { rupees } from "../lib/format";

/** A price that counts to its new value, so a bargain visibly ticks down. */
export function Rupees({ amount, className }: { amount: number; className?: string }) {
  const value = useMotionValue(amount);
  const text = useTransform(value, (v) => rupees(Math.round(v)));

  useEffect(() => {
    const controls = animate(value, amount, { duration: 0.9, ease: [0.16, 1, 0.3, 1] });
    return () => controls.stop();
  }, [amount, value]);

  return <motion.span className={className}>{text}</motion.span>;
}
