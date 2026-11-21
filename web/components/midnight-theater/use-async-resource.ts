"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { message } from "./types";

/** Keyed requests derive their pending state immediately from the current key.
 * Only completed asynchronous work updates React state. Aborting a stale key
 * prevents an older account, search, or list response from reaching the UI.
 */
export function useAsyncResource<T>(key: string | null, loader: (signal: AbortSignal) => Promise<T>) {
  const [result, setResult] = useState<{ key: string; data: T | null; error: string } | null>(null);
  const load = useEffectEvent(loader);
  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    void load(controller.signal).then(data => {
      if (!controller.signal.aborted) setResult({ key, data, error: "" });
    }).catch(failure => {
      if (!controller.signal.aborted) setResult({ key, data: null, error: message(failure) });
    });
    return () => controller.abort();
  }, [key]);
  const current = key !== null && result?.key === key ? result : null;
  return { data: current?.data ?? null, error: current?.error ?? "", loading: key !== null && current === null };
}
