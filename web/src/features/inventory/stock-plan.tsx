"use client";

import Link from "next/link";
import { useState } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { DataTable, type Column } from "@/components/data/data-table";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/format";
import { useFormat, usePresentation } from "@/lib/session";
import type { StockPlan, StockPlanLine, StockPlanStoreLine } from "@/lib/types";
import { useStockPlan } from "./decisions";

const TOP_ROWS = 8;

/**
 * What to order, hold or reduce per vehicle, sized by the measured forecast and the account's own assumptions. One-off
 * gross at risk (orders) and monthly carry cost (reductions) are different measures and are never added together.
 */
export function StockPlanPanel() {
  const { query } = useStockPlan();
  return (
    <QueryBoundary query={query} skeleton={<PanelSkeleton height={220} />}>
      {(d) =>
        d.status === "ok" ? (
          <Plan plan={d} />
        ) : d.status === "no_demand_data" ? (
          <NoDemand />
        ) : null
      }
    </QueryBoundary>
  );
}

function NoDemand() {
  const { t } = usePresentation();
  return (
    <section className="bg-card space-y-1 rounded-2xl border p-5 shadow-xs" aria-label={t("sp.title")}>
      <h2 className="font-heading text-[17px] leading-tight font-semibold tracking-[-0.01em]">{t("sp.title")}</h2>
      <p className="text-muted-foreground max-w-4xl text-sm leading-relaxed">{t("plan.step2.src_none")}</p>
    </section>
  );
}

function Plan({ plan }: { plan: StockPlan }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const s = plan.summary!;
  // Only the one case that changes how to read the numbers is still said out loud: the forecast and the stock data disagree too much
  // to blend, so the data's own demand is used.
  const scaleNote = plan.demand_scale_status === "out_of_range" ? t("sp.scale.out_of_range") : null;

  const [all, setAll] = useState(false);
  const [view, setView] = useState<"vehicle" | "store">("vehicle");
  const shown = (rows: StockPlanLine[]) => (all ? rows : rows.slice(0, TOP_ROWS));
  const more = Math.max(plan.order!.length, plan.reduce!.length) > TOP_ROWS;

  const vehicle: Column<StockPlanLine> = {
    key: "vehicle",
    header: t("sp.col.vehicle"),
    cell: (r) => <span className="font-medium">{r.vehicle}</span>,
    sort: (r) => r.vehicle,
  };
  const common: Column<StockPlanLine>[] = [
    {
      key: "stock",
      header: t("sp.col.stock"),
      align: "right",
      cell: (r) => `${fmt.num(r.on_hand)} + ${fmt.num(r.inbound)}`,
      sort: (r) => r.on_hand + r.inbound,
    },
    { key: "demand", header: t("sp.col.demand"), align: "right", cell: (r) => fmt.num(r.monthly_demand), sort: (r) => r.monthly_demand },
  ];
  const orderCols: Column<StockPlanLine>[] = [
    vehicle,
    ...common,
    {
      key: "days",
      header: t("sp.col.days_lead"),
      align: "right",
      cell: (r) => `${r.net_days_supply == null ? "–" : fmt.num(r.net_days_supply)} / ${fmt.num(r.lead_days)}`,
      sort: (r) => r.net_days_supply,
    },
    { key: "qty", header: t("sp.col.qty"), align: "right", cell: (r) => <span className="font-semibold">{fmt.num(r.qty)}</span>, sort: (r) => r.qty },
    { key: "risk", header: t("sp.col.risk"), align: "right", cell: (r) => fmt.money(r.gross_at_risk ?? 0), sort: (r) => r.gross_at_risk },
    { key: "capital", header: t("sp.col.capital"), align: "right", cell: (r) => fmt.money(r.capital_needed ?? 0), sort: (r) => r.capital_needed },
  ];
  const storeCols: Column<StockPlanStoreLine>[] = [
    { key: "dealer", header: t("ia.col.store"), cell: (r) => <span className="font-medium">{r.dealer}</span>, sort: (r) => r.dealer ?? "" },
    { key: "vehicle", header: t("sp.col.vehicle"), cell: (r) => r.vehicle, sort: (r) => r.vehicle },
    { key: "stock", header: t("sp.col.stock"), align: "right", cell: (r) => `${fmt.num(r.on_hand)} + ${fmt.num(r.inbound)}`, sort: (r) => r.on_hand + r.inbound },
    { key: "demand", header: t("sp.col.demand"), align: "right", cell: (r) => fmt.num(r.monthly_demand), sort: (r) => r.monthly_demand },
    {
      key: "days",
      header: t("sp.col.days_lead"),
      align: "right",
      cell: (r) => `${r.net_days_supply == null ? "–" : fmt.num(r.net_days_supply)} / ${fmt.num(r.lead_days)}`,
      sort: (r) => r.net_days_supply,
    },
    { key: "qty", header: t("sp.col.qty"), align: "right", cell: (r) => <span className="font-semibold">{fmt.num(r.qty)}</span>, sort: (r) => r.qty },
    { key: "risk", header: t("sp.col.risk"), align: "right", cell: (r) => fmt.money(r.gross_at_risk), sort: (r) => r.gross_at_risk },
    { key: "capital", header: t("sp.col.capital"), align: "right", cell: (r) => fmt.money(r.capital_needed), sort: (r) => r.capital_needed },
  ];
  const reduceCols: Column<StockPlanLine>[] = [
    vehicle,
    ...common,
    {
      key: "days",
      header: t("sp.col.days"),
      align: "right",
      cell: (r) => (r.net_days_supply == null ? "–" : fmt.num(r.net_days_supply)),
      sort: (r) => r.net_days_supply,
    },
    { key: "qty", header: t("sp.col.surplus"), align: "right", cell: (r) => <span className="font-semibold">{fmt.num(r.qty)}</span>, sort: (r) => r.qty },
    { key: "aged", header: t("sp.col.aged"), align: "right", cell: (r) => fmt.num(r.aged_units ?? 0), sort: (r) => r.aged_units },
    { key: "tied", header: t("sp.col.tied"), align: "right", cell: (r) => fmt.money(r.capital_tied ?? 0), sort: (r) => r.capital_tied },
    { key: "carry", header: t("sp.col.carry"), align: "right", cell: (r) => fmt.money(r.carry_per_month ?? 0), sort: (r) => r.carry_per_month },
    {
      key: "note",
      header: t("sp.col.note"),
      cell: (r) =>
        [r.not_selling ? t("sp.note.notselling") : null, r.defer_inbound ? t("sp.note.defer", { n: r.defer_inbound }) : null]
          .filter(Boolean)
          .join(" · ") || t("sp.note.none"),
    },
  ];

  return (
    <section className="bg-card space-y-5 rounded-2xl border p-5 shadow-xs" aria-label={t("sp.title")}>
      <div className="space-y-1">
        <h2 className="font-heading text-[17px] leading-tight font-semibold tracking-[-0.01em]">{t("sp.title")}</h2>
        {scaleNote && <p className="text-muted-foreground text-xs">{scaleNote}</p>}
        {plan.demand_source === "recent_sales" && <p className="text-muted-foreground text-xs">{t("plan.step2.src_recent")}</p>}
        {(plan.committed?.length ?? 0) > 0 && (
          <p className="text-success text-xs font-medium" role="status">{t("ia.after.note", { n: plan.committed!.length })}</p>
        )}
        {plan.freshness?.stale && (
          <p className="text-warning text-xs" role="status">
            {t("plan.step2.stale", { date: formatDate(plan.freshness.as_of, lang), days: plan.freshness.age_days })}
          </p>
        )}
        <p>
          <Link href="/forecasting" className="text-primary text-xs font-medium hover:underline">{t("sp.to_forecast")} →</Link>
        </p>
      </div>

      {plan.order!.length === 0 && plan.reduce!.length === 0 ? (
        <p className="text-muted-foreground text-sm">{t("sp.empty")}</p>
      ) : (
        <>
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">{t("sp.order.title")}</h3>
            <p className="text-muted-foreground text-xs">
              {t("sp.order.summary", { units: fmt.num(s.order_units), lines: s.order_lines, capital: fmt.money(s.order_capital), gross: fmt.money(s.gross_at_risk) })}
            </p>
            {plan.order!.length > 0 && (
              <div className="flex gap-2">
                {(["vehicle", "store"] as const).map((v) => (
                  <Button key={v} variant={view === v ? "default" : "outline"} size="sm" onClick={() => setView(v)}>
                    {t(`sp.view.${v}`)}
                  </Button>
                ))}
              </div>
            )}
            {plan.order!.length > 0 &&
              (view === "vehicle" ? (
                <DataTable columns={orderCols} rows={shown(plan.order!)} rowKey={(r, i) => `o${i}${r.vehicle}`} initialSort={{ key: "risk", dir: "desc" }} />
              ) : (
                <DataTable columns={storeCols} rows={plan.by_store ?? []} rowKey={(r, i) => `s${i}${r.dealer}${r.vehicle_id}`} pageSize={10} total={plan.by_store_total} />
              ))}
          </div>
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">{t("sp.reduce.title")}</h3>
            <p className="text-muted-foreground text-xs">
              {t("sp.reduce.summary", { units: fmt.num(s.reduce_units), lines: s.reduce_lines, capital: fmt.money(s.capital_tied), carry: fmt.money(s.carry_per_month) })}
            </p>
            {plan.reduce!.length > 0 && (
              <DataTable columns={reduceCols} rows={shown(plan.reduce!)} rowKey={(r, i) => `r${i}${r.vehicle}`} initialSort={{ key: "tied", dir: "desc" }} />
            )}
          </div>
        </>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted-foreground text-xs">{t("sp.hold", { n: plan.hold_count ?? 0 })}</p>
        {more && (
          <Button variant="outline" size="sm" onClick={() => setAll((v) => !v)}>
            {all ? t("sp.show_top", { n: TOP_ROWS }) : t("sp.show_all", { n: Math.max(plan.order!.length, plan.reduce!.length) })}
          </Button>
        )}
      </div>
    </section>
  );
}
