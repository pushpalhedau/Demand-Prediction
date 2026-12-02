"use client";

import { useSyncExternalStore } from "react";

/**
 * A set of ids kept in memory and mirrored to this browser's storage, for per-viewer marks such as "reviewed". The mirror is
 * best-effort (private windows block it); the page works either way. Every reader of the set updates when it changes.
 */
export function createLocalSet(storageKey: string) {
  const EMPTY: ReadonlySet<string> = new Set();
  const listeners = new Set<() => void>();
  let current: ReadonlySet<string> | null = null;

  const load = (): ReadonlySet<string> => {
    try {
      const raw = window.localStorage.getItem(storageKey);
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      return new Set(Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : []);
    } catch {
      return new Set();
    }
  };
  const snapshot = () => (current ??= load());
  const subscribe = (cb: () => void) => {
    listeners.add(cb);
    return () => void listeners.delete(cb);
  };

  function toggle(id: string): void {
    const next = new Set(snapshot());
    if (!next.delete(id)) next.add(id);
    current = next;
    try {
      window.localStorage.setItem(storageKey, JSON.stringify([...next]));
    } catch {
      /* blocked storage: the mark still holds until the page is closed */
    }
    listeners.forEach((cb) => cb());
  }

  const useSet = () => useSyncExternalStore(subscribe, snapshot, () => EMPTY);
  return { useSet, toggle };
}
