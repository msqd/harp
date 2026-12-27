import { useSyncExternalStore } from "react";

/** From here the filters stand beside the list: Tailwind's `lg`. */
const WIDE = "(min-width: 64rem)";

function subscribe(changed: () => void) {
  const query = window.matchMedia(WIDE);
  query.addEventListener("change", changed);
  return () => query.removeEventListener("change", changed);
}

/** Whether the window is a desk's rather than a phone's. */
export const useWide = () => useSyncExternalStore(subscribe, () => window.matchMedia(WIDE).matches);
