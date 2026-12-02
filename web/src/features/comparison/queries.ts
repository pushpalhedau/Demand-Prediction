"use client";

import { useDashboardQuery } from "@/lib/query";
import type { Dimension, Drivers, Measure } from "@/lib/types";

/** Who moved against the group: the cards and the bars read the same answer, so it is fetched once. */
export function useDrivers(measure: Measure, dimension: Dimension) {
  return useDashboardQuery<Drivers>("cmp-drivers", "/api/comparison/drivers", { params: { measure, dimension } });
}
