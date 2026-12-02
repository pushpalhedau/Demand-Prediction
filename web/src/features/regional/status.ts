import type { StoreRow } from "@/lib/types";

export type Status = "behind" | "sliding" | "ahead" | "ok";

/** Where a store stands, in the order that matters: behind its target, then going backwards, then ahead, else on pace. */
export function statusOf(r: Pick<StoreRow, "attainment_pct" | "yoy_units_pct">, behindLine: number): Status {
  if (r.attainment_pct !== null && r.attainment_pct < behindLine) return "behind";
  if (r.yoy_units_pct !== null && r.yoy_units_pct < 0) return "sliding";
  if (r.attainment_pct !== null && r.attainment_pct >= 100) return "ahead";
  return "ok";
}

export const STATUS_TONE: Record<Status, string> = {
  behind: "bg-destructive/10 text-destructive",
  sliding: "bg-warning/15 text-warning",
  ahead: "bg-success/10 text-success",
  ok: "bg-muted text-muted-foreground",
};
