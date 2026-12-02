"use client";

import { useSyncExternalStore } from "react";

/**
 * Small per-viewer marks (id → value) kept in memory and mirrored to this browser's storage, for things like "contacted" or
 * "snoozed". The mirror is best-effort (private windows block it); every reader updates when a mark changes.
 */
export function createLocalMap<V>(storageKey: string) {
  const EMPTY: Readonly<Record<string, V>> = {};
  const listeners = new Set<() => void>();
  let current: Readonly<Record<string, V>> | null = null;

  const load = (): Readonly<Record<string, V>> => {
    try {
      const raw = window.localStorage.getItem(storageKey);
      const parsed: unknown = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? (parsed as Record<string, V>) : {};
    } catch {
      return {};
    }
  };
  const snapshot = () => (current ??= load());
  const subscribe = (cb: () => void) => {
    listeners.add(cb);
    return () => void listeners.delete(cb);
  };

  /** Set a mark, or clear it with null. */
  function set(id: string, value: V | null): void {
    const next = { ...snapshot() };
    if (value === null) delete next[id];
    else next[id] = value;
    current = next;
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      /* blocked storage: the mark still holds until the page is closed */
    }
    listeners.forEach((cb) => cb());
  }

  const useMap = () => useSyncExternalStore(subscribe, snapshot, () => EMPTY);
  return { useMap, set };
}
