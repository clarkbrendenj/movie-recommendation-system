"use client";

import { createContext, useContext, useState, useSyncExternalStore, type ReactNode } from "react";
import { LayoutGrid, List } from "lucide-react";
import "./collection-view.css";

type CollectionView = "posters" | "compact";
// Preserve existing collection-view preferences across the Midnight Theater rename.
const STORAGE_KEY = "afterglow.collection-view.v1";
const CollectionViewContext = createContext<{ view: CollectionView; setView: (view: CollectionView) => void }>({ view: "posters", setView: () => {} });
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => { listeners.delete(listener); window.removeEventListener("storage", listener); };
}
function storedView(): CollectionView {
  try { return localStorage.getItem(STORAGE_KEY) === "compact" ? "compact" : "posters"; }
  catch { return "posters"; }
}

/** This browser-only presentation preference contains no account or title data. */
export function CollectionViewProvider({ children }: { children: ReactNode }) {
  const savedView = useSyncExternalStore(subscribe, storedView, () => "posters" as const);
  const [visitView, setVisitView] = useState<CollectionView | null>(null);
  const view = visitView ?? savedView;
  function setView(next: CollectionView) {
    try {
      localStorage.setItem(STORAGE_KEY, next); setVisitView(null);
      for (const listener of listeners) listener();
    } catch { setVisitView(next); /* Keep the preference for this visit. */ }
  }
  return <CollectionViewContext.Provider value={{ view, setView }}>{children}</CollectionViewContext.Provider>;
}

export function useCollectionView() { return useContext(CollectionViewContext); }

export function CollectionViewToggle() {
  const { view, setView } = useCollectionView();
  return <div className="collection-view-toolbar"><span>View</span><div className="collection-view-toggle" role="group" aria-label="Title listing view">
    <button type="button" aria-pressed={view === "posters"} onClick={() => setView("posters")}><LayoutGrid size={16} /><span>Posters</span></button>
    <button type="button" aria-pressed={view === "compact"} onClick={() => setView("compact")}><List size={17} /><span>Compact</span></button>
  </div></div>;
}
