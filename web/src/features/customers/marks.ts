"use client";

import { createLocalMap } from "@/lib/local-map";

export interface ContactMark {
  state: "contacted" | "snoozed";
  /** ISO timestamp of when the mark was made. */
  at: string;
}

export const SNOOZE_DAYS = 30;
export const contactMarks = createLocalMap<ContactMark>("predictax.customers.contact");

/** The mark that still counts: a snooze lapses after SNOOZE_DAYS, a "contacted" stays until undone. */
export function activeMark(mark: ContactMark | undefined, now = Date.now()): ContactMark | null {
  if (!mark) return null;
  if (mark.state === "snoozed" && now - Date.parse(mark.at) > SNOOZE_DAYS * 86_400_000) return null;
  return mark;
}

export type ReasonSlug = "lease" | "overdue" | "lapsed" | "churn";

const SLUG: Record<string, ReasonSlug> = {
  "Lease maturing": "lease",
  "Overdue for next vehicle": "overdue",
  "Lapsed high-value": "lapsed",
  "Churn-risk spike": "churn",
};

/** The reason's stable key (the API sends English labels); an unknown reason reads as "at risk". */
export const reasonSlug = (reason: string): ReasonSlug => SLUG[reason] ?? "churn";
