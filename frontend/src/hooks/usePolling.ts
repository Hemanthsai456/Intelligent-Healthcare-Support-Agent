import { useEffect, useRef } from "react";

export const CLAIM_POLL_MS = 10_000;

/** Calls `fn` every `ms` while the browser tab is visible, and at once when the user returns to it. */
export function usePolling(fn: () => void, ms: number, active = true) {
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => {
    if (!active) return;
    const tick = () => document.visibilityState === "visible" && latest.current();
    const timer = window.setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [ms, active]);
}
