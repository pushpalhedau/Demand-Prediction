"use client";

import { useDashboardQuery } from "./query";
import type { StoreDetail } from "./types";

/** One rooftop's scorecard row, its ranks in the group and the group's own figures (the 404 case is the query's error). */
export function useStoreDetail(id: string) {
  return useDashboardQuery<StoreDetail>("store-detail", `/api/regional/store/${encodeURIComponent(id)}`, { enabled: Boolean(id) });
}
