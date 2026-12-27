import { useEffect, useRef, useState } from "react";

/** Without a change for this long, a value changed from the keyboard is the one meant. */
const SETTLED = 500;

interface Gradual<Shown, Kept> {
  /** What is kept, in the address for one. */
  value: Kept;
  toShown: (value: Kept) => Shown;
  /** What to keep of what is shown. Nothing while it is half written. */
  toKept: (shown: Shown) => Kept | undefined;
  keep: (value: Kept) => void;
}

/**
 * A value which changes many times on the way to the one meant: a slider dragged, a date typed. Each step is shown, the
 * last one alone is kept: when the pointer or the focus leaves, or after a while without a change.
 */
export function useGradualChange<Shown, Kept>({ value, toShown, toKept, keep }: Gradual<Shown, Kept>) {
  const kept = JSON.stringify(value);
  // Shown over the value it was drawn from: another one, by Back for example, takes its place.
  const [draft, setDraft] = useState<{ shown: Shown; over: string }>();
  const latest = useRef({ kept, toKept, keep });
  const pending = useRef<{ shown: Shown } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const held = useRef(false);

  useEffect(() => {
    latest.current = { kept, toKept, keep };
  });
  // biome-ignore lint/correctness/useExhaustiveDependencies: a change on its way was of the previous value
  useEffect(() => {
    pending.current = null;
    clearTimeout(timer.current);
    return () => clearTimeout(timer.current);
  }, [kept]);

  function settle() {
    clearTimeout(timer.current);
    if (!pending.current) {
      return;
    }
    const { shown } = pending.current;
    pending.current = null;
    const next = latest.current.toKept(shown);
    const key = JSON.stringify(next);
    if (next !== undefined && key !== latest.current.kept) {
      setDraft({ shown, over: key });
      latest.current.keep(next);
    }
  }

  return {
    shown: draft?.over === kept ? draft.shown : toShown(value),
    change(shown: Shown, { settled = false } = {}) {
      setDraft({ shown, over: kept });
      pending.current = { shown };
      clearTimeout(timer.current);
      if (settled) {
        settle();
      } else if (!held.current) {
        timer.current = setTimeout(settle, SETTLED);
      }
    },
    /** For the element around the controls. */
    around: {
      onBlur: settle,
      onPointerDown() {
        held.current = true;
        const release = () => {
          held.current = false;
          window.removeEventListener("pointerup", release);
          window.removeEventListener("pointercancel", release);
          settle();
        };
        window.addEventListener("pointerup", release);
        window.addEventListener("pointercancel", release);
      },
    },
  };
}
