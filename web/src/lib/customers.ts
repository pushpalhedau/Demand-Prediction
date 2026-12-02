"use client";

import { useDashboardQuery } from "./query";
import type { CustomerDetail } from "./types";

/** One customer's page data (the 404 case is the query's error). */
export function useCustomerDetail(id: string) {
  return useDashboardQuery<CustomerDetail>("cu-detail", `/api/customers/${encodeURIComponent(id)}`, { enabled: Boolean(id) });
}
