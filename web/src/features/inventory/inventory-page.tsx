"use client";

import { MarketPulse } from "@/features/sentiment/market-pulse";
import { X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { PanelSkeleton } from "@/components/data/chart-card";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { EmptyState } from "@/components/data/states";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/chart";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useFilters } from "@/lib/filters";
import { formatDate } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import { useStoreDetail } from "@/lib/stores";
import { cn } from "@/lib/utils";
import type { StockHealth } from "@/lib/types";
import { ActionQueue } from "./action-queue";
import { useApproved } from "./decisions";
import { StockPlanPanel } from "./stock-plan";

type Health = Required<Pick<StockHealth, "kpis" | "thresholds">> & Pick<StockHealth, "coverage" | "committed">;

const BLUE = "var(--chart-1)";
const TEAL = "var(--brand-to)";
const GREY = "color-mix(in oklch, var(--muted-foreground) 45%, transparent)";

export function InventoryPage() {
  const { t } = usePresentation();
  const [agedDays, setAgedDays] = useState(90);
  const approved = useApproved();
  const query = useDashboardQuery<StockHealth>("inv-health", "/api/inventory/stock-health", {
    params: { aged_days: agedDays, commit: approved.length ? JSON.stringify(approved) : undefined },
    keepPrevious: true,
  });

  const threshold = (
    <div className="flex items-center gap-2">
      <span className="text-muted-foreground text-xs">{t("inv.aged_threshold")}</span>
      <Select value={String(agedDays)} onValueChange={(v) => setAgedDays(Number(v))}>
        <SelectTrigger size="sm" className="bg-card h-8 w-28 rounded-full border-0 px-3 text-xs shadow-none"><SelectValue /></SelectTrigger>
        <SelectContent>
          {(query.data?.thresholds ?? [45, 60, 75, 90, 120]).map((d) => (
            <SelectItem key={d} value={String(d)}>{t("inv.days", { n: d })}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );

  return (
    <QueryBoundary
      query={query}
      skeleton={
        <div className="space-y-5">
          <PanelSkeleton height={130} />
          <PanelSkeleton height={340} />
        </div>
      }
    >
      {(d) => (d.status === "ok" ? <Content data={d as Health} threshold={threshold} /> : <PageHeading eyebrow={t("tab.inventory")} headline={t("inv.empty")} actions={threshold} />)}
    </QueryBoundary>
  );
}

/** When the page is scoped to one store (?store=), say which, with a way back to the whole group. */
function StoreScope() {
  const { t } = usePresentation();
  const { filters, update, storeFromPath } = useFilters();
  const store = useStoreDetail(storeFromPath ? "" : filters.store);
  if (!filters.store || storeFromPath) return null;
  const name = store.data?.store.dealer_name ?? filters.store;
  return (
    <button
      type="button"
      onClick={() => update({ store: "" })}
      className="bg-secondary text-secondary-foreground hover:bg-accent inline-flex items-center gap-1 rounded-sm px-2 py-1 font-medium transition-colors"
      aria-label={`${t("scope.remove")}: ${name}`}
    >
      {name}
      <X className="size-3" aria-hidden />
    </button>
  );
}

function StatCard({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="bg-card flex flex-col gap-3 rounded-2xl border p-5 shadow-xs">
      <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{label}</p>
      {children}
    </div>
  );
}

const Big = ({ value, unit }: { value: string; unit?: string }) => (
  <p className="flex items-baseline gap-1.5">
    <span className="font-heading tabular text-3xl leading-none font-semibold tracking-[-0.02em]">{value}</span>
    {unit && <span className="text-muted-foreground text-sm">{unit}</span>}
  </p>
);

/** A two-part bar: `a` solid, the remainder lighter. */
function SplitBar({ a, b, colorA = BLUE, colorB = "color-mix(in oklch, var(--chart-1) 40%, white)" }: { a: number; b: number; colorA?: string; colorB?: string }) {
  const total = a + b || 1;
  return (
    <div className="flex h-1.5 overflow-hidden rounded-full" role="img">
      <div style={{ width: `${(a / total) * 100}%`, background: colorA }} />
      <div className="flex-1" style={{ background: colorB }} />
    </div>
  );
}

function Content({ data, threshold }: { data: Health; threshold: ReactNode }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const { data: me } = useMe();
  const k = data.kpis;
  const state = k.net_days_supply < k.healthy_low ? "below" : k.net_days_supply > k.healthy_high ? "above" : "inside";
  const supplyNote =
    state === "below"
      ? t("inv.kpi.below", { n: fmt.num(k.healthy_low - k.net_days_supply) })
      : state === "above"
        ? t("inv.kpi.above", { n: fmt.num(k.net_days_supply - k.healthy_high) })
        : t("inv.kpi.inside", { low: k.healthy_low, high: k.healthy_high });
  const scaleMax = Math.max(100, Math.ceil((k.net_days_supply * 1.1) / 25) * 25, k.healthy_high + 25);
  const at = (v: number) => `${Math.min(100, (v / scaleMax) * 100)}%`;
  const other = Math.max(0, k.carry_per_month - k.floorplan_per_month);
  const asOf = me?.data_range.to ? t("ov.meta.asof", { date: formatDate(me.data_range.to, lang) }) : null;

  return (
    <div className="space-y-5">
      <MarketPulse context="inventory" />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
          {[asOf, me?.organisation.currency].filter(Boolean).join(" · ")}
          <StoreScope />
        </p>
        {threshold}
      </div>

      <ActionQueue />

      {(data.committed ?? 0) > 0 && (
        <p className="text-success -mb-2 text-xs font-medium" role="status">{t("ia.kpi.note", { n: data.committed ?? 0 })}</p>
      )}

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
        <StatCard label={t("inv.kpi.supply_short")}>
          <Big value={fmt.num(k.net_days_supply)} unit={t("inv.days_unit")} />
          <div role="img" aria-label={supplyNote}>
            <div className="bg-muted relative h-1.5 rounded-full">
              <div className="bg-success/30 absolute inset-y-0 rounded-full" style={{ left: at(k.healthy_low), width: `${((k.healthy_high - k.healthy_low) / scaleMax) * 100}%` }} />
              <div className="bg-foreground absolute -inset-y-1 w-0.5 rounded-full" style={{ left: at(k.net_days_supply) }} />
            </div>
            <div className="text-muted-foreground tabular relative mt-1.5 h-3 text-[10px]">
              <span className="absolute left-0">0</span>
              <span className="absolute -translate-x-1/2" style={{ left: at(k.healthy_low) }}>{k.healthy_low}</span>
              <span className="absolute -translate-x-1/2" style={{ left: at(k.healthy_high) }}>{k.healthy_high}</span>
              <span className="absolute right-0">{scaleMax}</span>
            </div>
          </div>
          <p className={cn("text-xs font-medium", state === "inside" ? "text-success" : "text-destructive")}>{supplyNote}</p>
          <p className="text-muted-foreground tabular text-xs">
            {t("inv.kpi.in_transit", { n: fmt.num(k.in_transit) })} · {t("inv.kpi.on_order", { n: fmt.num(k.on_order) })}
          </p>
        </StatCard>

        <StatCard label={t("inv.kpi.aged", { n: k.aged_days })}>
          <Big value={fmt.num(k.aged_units)} unit={t("inv.kpi.aged_share", { pct: fmt.num(k.units ? (k.aged_units / k.units) * 100 : 0) })} />
          <div className="grid grid-cols-2 gap-3">
            <div>
              <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{t("inv.kpi.capital_tied")}</p>
              <p className="font-heading tabular text-base font-semibold">{fmt.money(k.aged_capital)}</p>
            </div>
            <div>
              <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{t("inv.kpi.burn")}</p>
              <p className="font-heading tabular text-destructive text-base font-semibold">{t("inv.kpi.per_month_short", { v: fmt.money(k.aged_burn_per_month) })}</p>
            </div>
          </div>
          <p className="text-muted-foreground text-xs">{t("inv.kpi.threshold_note", { n: k.aged_days })}</p>
        </StatCard>

        <StatCard label={t("inv.kpi.holding")}>
          <Big value={fmt.money(k.carry_per_month)} unit={t("inv.kpi.per_month")} />
          <SplitBar a={k.floorplan_per_month} b={other} />
          <div className="text-muted-foreground tabular flex justify-between text-xs">
            <span>{t("inv.kpi.floorplan", { v: fmt.money(k.floorplan_per_month) })}</span>
            <span>{t("inv.kpi.other_carry", { v: fmt.money(other) })}</span>
          </div>
          <p className="text-muted-foreground text-xs">{t("inv.kpi.against_cost", { v: fmt.money(k.cost_value) })}</p>
        </StatCard>
      </div>

      <Coverage coverage={data.coverage} />

      <StockPlanPanel />
    </div>
  );
}

function Coverage({ coverage }: { coverage: Health["coverage"] }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  if (!coverage) return <EmptyState title={t("inv.cov.none")} />;
  const config = {
    demand: { label: t("inv.cov.demand"), color: GREY },
    stock: { label: t("inv.cov.in_stock"), color: BLUE },
    inbound: { label: t("inv.cov.inbound"), color: TEAL },
  } satisfies ChartConfig;
  const inbound = Math.max(0, coverage.with_pipeline - coverage.on_hand);
  const rows = coverage.demand.map((d) => ({
    label: t("inv.cov.next", { n: d.days }),
    demand: d.units,
    stock: coverage.on_hand,
    inbound,
    stockPct: (coverage.on_hand / (d.units || 1)) * 100,
    pipePct: (coverage.with_pipeline / (d.units || 1)) * 100,
    short: Math.max(0, d.units - coverage.with_pipeline),
  }));
  const top = Math.max(coverage.with_pipeline, ...coverage.demand.map((d) => d.units)) * 1.25;
  const d30 = coverage.demand[0]?.units ?? 0;
  const d90 = coverage.demand[coverage.demand.length - 1]?.units ?? 0;
  const headline = t("inv.cov.head", { now: fmt.num((coverage.on_hand / (d30 || 1)) * 100), pipe: fmt.num((coverage.with_pipeline / (d90 || 1)) * 100) });
  const shortBy = new Map(rows.map((r) => [r.label, r.short]));

  const key = (
    <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
      <span className="ml-auto flex items-center gap-3">
        {[
          [BLUE, t("inv.cov.in_stock")],
          [TEAL, t("inv.cov.inbound")],
          [GREY, t("inv.cov.demand")],
        ].map(([c, l]) => (
          <span key={l} className="flex items-center gap-1.5"><span className="size-2.5 rounded-[2px]" style={{ background: c }} />{l}</span>
        ))}
      </span>
    </span>
  );

  return (
    <ChartFrame card headline={headline} description={key} csv={{ filename: "forecast_coverage.csv", headers: [t("inv.cov.title"), t("inv.cov.demand"), t("inv.cov.in_stock"), t("inv.cov.inbound")], rows: rows.map((r) => [r.label, r.demand, r.stock, r.inbound]) }}>
      {(height) => (
        <ChartContainer config={config} className="w-full" style={{ height: height - 20 }}>
          <BarChart data={rows} margin={{ left: 0, right: 12, top: 36, bottom: 16 }} barGap={6} barCategoryGap="30%">
            <CartesianGrid vertical={false} strokeOpacity={0.6} />
            <XAxis
              dataKey="label"
              tickLine={false}
              axisLine={false}
              height={44}
              tick={({ x, y, payload }: { x?: number | string; y?: number | string; payload?: { value: string } }) => payload && (
                <g transform={`translate(${Number(x)},${Number(y)})`}>
                  <text y={14} textAnchor="middle" fontSize={12} className="fill-foreground">{payload.value}</text>
                  {(shortBy.get(payload.value) ?? 0) > 0 && (
                    <text y={30} textAnchor="middle" fontSize={11} className="fill-destructive">{t("inv.cov.short", { n: fmt.num(shortBy.get(payload.value) ?? 0) })}</text>
                  )}
                </g>
              )}
            />
            <YAxis domain={[0, top]} tickFormatter={(v: number) => fmt.num(v)} tickLine={false} axisLine={false} width={52} />
            <ChartTooltip
              cursor={{ fill: "var(--muted)", opacity: 0.4 }}
              content={({ active, payload }) => {
                const r = payload?.[0]?.payload as (typeof rows)[number] | undefined;
                return active && r ? (
                  <div className="bg-background grid gap-0.5 rounded-lg border px-3 py-2 text-xs shadow-xl">
                    <p className="text-sm font-medium">{r.label}</p>
                    <p className="tabular">{t("inv.cov.tip", { n: fmt.num(r.demand) })}</p>
                    <p className="text-muted-foreground tabular">{t("inv.cov.in_stock")}: {fmt.num(r.stock)} · {t("inv.cov.inbound")}: {fmt.num(r.inbound)}</p>
                  </div>
                ) : null;
              }}
            />
            <Bar dataKey="demand" fill="var(--color-demand)" radius={[3, 3, 0, 0]} maxBarSize={72} />
            <Bar dataKey="stock" stackId="supply" fill="var(--color-stock)" maxBarSize={72} />
            <Bar dataKey="inbound" stackId="supply" fill="var(--color-inbound)" radius={[3, 3, 0, 0]} maxBarSize={72}>
              <LabelList
                content={(p: { x?: number | string; y?: number | string; width?: number | string; index?: number }) => {
                  const r = rows[p.index ?? 0];
                  if (!r || p.x === undefined || p.y === undefined) return null;
                  const cx = Number(p.x) + Number(p.width ?? 0) / 2;
                  const ok = r.stockPct >= 100;
                  return (
                    <g>
                      <text x={cx} y={Number(p.y) - 20} textAnchor="middle" fontSize={11} className="fill-muted-foreground tabular">{t("inv.cov.with_inbound", { pct: fmt.num(r.pipePct) })}</text>
                      <text x={cx} y={Number(p.y) - 6} textAnchor="middle" fontSize={12} fontWeight={600} className={ok ? "fill-success" : "fill-destructive"}>{fmt.num(r.stockPct)}%</text>
                    </g>
                  );
                }}
              />
            </Bar>
          </BarChart>
        </ChartContainer>
      )}
    </ChartFrame>
  );
}
