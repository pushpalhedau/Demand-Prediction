"use client";

import { useMemo, useSyncExternalStore } from "react";
import { useDashboardQuery } from "@/lib/query";
import type { StockPlan } from "@/lib/types";

const STORAGE_KEY = "predictax.inventory.actions";
const MAX_APPROVED = 300; // the same cap the server enforces

export type Decision = "approved" | "skipped";
export type Decisions = Record<string, Decision>;

function loadDecisions(): Decisions {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? (parsed as Decisions) : {};
  } catch {
    return {};
  }
}

/** Decisions live in memory and are mirrored to this browser's storage; the mirror is best-effort (private windows block it). */
const EMPTY: Decisions = {};
const listeners = new Set<() => void>();
let current: Decisions | null = null;
const subscribe = (cb: () => void) => {
  listeners.add(cb);
  return () => void listeners.delete(cb);
};
const snapshot = () => (current ??= loadDecisions());
const serverSnapshot = () => EMPTY;

function commit(next: Decisions): void {
  current = next;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    /* blocked storage: the choice still holds until the page is closed */
  }
  listeners.forEach((cb) => cb());
}

export function setDecision(id: string, value: Decision | null): void {
  const next = { ...snapshot() };
  if (value) next[id] = value;
  else delete next[id];
  commit(next);
}

/** Forget every approval (skips stay): the plan goes back to the data as it stands. */
export function resetApproved(): void {
  commit(Object.fromEntries(Object.entries(snapshot()).filter(([, v]) => v !== "approved")));
}

export const useDecisions = () => useSyncExternalStore(subscribe, snapshot, serverSnapshot);

/** The ids the dealer approved, sorted so the same set always makes the same request. */
export function useApproved(): string[] {
  const decisions = useDecisions();
  return useMemo(() => Object.keys(decisions).filter((id) => decisions[id] === "approved").sort().slice(0, MAX_APPROVED), [decisions]);
}

/**
 * The stock plan as it would stand if the dealer carried out the actions they approved. The approvals are sent with the request, so
 * the server recalculates and the action queue and the tables always read the same plan. With nothing approved it is the plain plan
 * (and shares its cache with the Monthly Plan).
 */
export function useStockPlan() {
  const decisions = useDecisions();
  const approved = useApproved();
  const query = useDashboardQuery<StockPlan>(approved.length ? "inv-plan-commit" : "inv-plan", "/api/inventory/stock-plan", {
    params: approved.length ? { commit: JSON.stringify(approved) } : undefined,
    keepPrevious: true,
  });
  return { query, decisions };
}
