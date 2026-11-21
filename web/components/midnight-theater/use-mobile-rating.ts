"use client";

import { useSyncExternalStore } from "react";

// Include short, touch-oriented landscape screens as well as narrow phones.
const MOBILE_RATING_QUERY = "(max-width: 700px), (max-height: 500px) and (pointer: coarse)";

function subscribe(onChange: () => void) {
  const media = window.matchMedia(MOBILE_RATING_QUERY);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

function snapshot() { return window.matchMedia(MOBILE_RATING_QUERY).matches; }

/** Keep server markup stable, then follow the browser's rating-editor layout. */
export function useMobileRating() {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}
