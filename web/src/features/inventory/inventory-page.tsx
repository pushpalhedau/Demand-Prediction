"use client";

import { CircleCheck, Download } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine, Scatter, ScatterChart, XAxis, YAxis, ZAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { Panel, PanelSkeleton } from "@/components/data/chart-card";
import { DataTable, type Column } from "@/components/data/data-table";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { EmptyState } from "@/components/data/states";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/chart";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { downloadCsv } from "@/lib/csv";
import { formatDate } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { StockHealth } from "@/lib/types";

type Health = Required<Pick<StockHealth, "kpis" | "aging" | "stock_vs_demand" | "reorder" | "aged" | "thresholds">> & Pick<StockHealth, "coverage">;

const POSITION_COLOR = { healthy: "var(--success)", below_reorder: "var(--warning)", overstocked: "var(--destructive)" } as const;
const BLUE = "var(--chart-1)";
const TEAL = "var(--brand-to)";
const GREY = "color-mix(in oklch, var(--muted-foreground) 45%, transparent)";

/** Blue ramp from light to dark: age is a sequence, so one hue; the last (oldest) bucket is red. */
const agingFill = (i: number, n: number) => (i === n - 1 ? "var(--destructive)" : `color-mix(in oklch, ${BLUE} ${Math.round(30 + (i / Math.max(1, n - 2)) * 70)}%, white)`);

export function InventoryPage() {
  const { t } = usePresentation();
  const [agedDays, setAgedDays] = useState(90);
  const query = useDashboardQuery<StockHealth>("inv-health", "/api/inventory/stock-health", { params: { aged_days: agedDays } });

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
  const pipeline = k.in_transit + k.on_order;
  const scaleMax = Math.max(100, Math.ceil((k.net_days_supply * 1.1) / 25) * 25, k.healthy_high + 25);
  const at = (v: number) => `${Math.min(100, (v / scaleMax) * 100)}%`;
  const other = Math.max(0, k.carry_per_month - k.floorplan_per_month);
  const asOf = me?.data_range.to ? t("ov.meta.asof", { date: formatDate(me.data_range.to, lang) }) : null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted-foreground text-xs">{[asOf, me?.organisation.currency].filter(Boolean).join(" · ")}</p>
        {threshold}
      </div>

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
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
        </StatCard>

        <StatCard label={t("inv.kpi.pipeline_label")}>
          <Big value={fmt.num(pipeline)} unit={t("inv.unit_word")} />
          <SplitBar a={k.in_transit} b={k.on_order} />
          <div className="text-muted-foreground tabular flex justify-between text-xs">
            <span>{t("inv.kpi.in_transit", { n: fmt.num(k.in_transit) })}</span>
            <span>{t("inv.kpi.on_order", { n: fmt.num(k.on_order) })}</span>
          </div>
          <p className="text-muted-foreground text-xs">{t("inv.kpi.pipeline_share", { pct: fmt.num(k.units ? (pipeline / k.units) * 100 : 0) })}</p>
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

      <div className="grid gap-5 xl:grid-cols-2">
        <AgingLadder aging={data.aging} days={k.aged_days} />
        <StockVsDemand data={data.stock_vs_demand} />
      </div>

      <Reorder rows={data.reorder} />
      <AgedStock rows={data.aged} days={k.aged_days} />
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
      {t("inv.cov.caption")}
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

function AgingLadder({ aging, days }: { aging: Health["aging"]; days: number }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const [metric, setMetric] = useState<"units" | "capital">("units");
  const rows = aging.map((a, i) => ({ ...a, value: metric === "units" ? a.units : a.capital_amt, fill: agingFill(i, aging.length) }));
  const config = { value: { label: metric === "units" ? t("ov.trend.units") : t("inv.capital"), color: BLUE } } satisfies ChartConfig;
  const label = (v: number) => (metric === "units" ? fmt.num(v) : fmt.money(v));
  return (
    <Panel
      card
      title={t("inv.aging.title")}
      description={t("inv.aging.sub")}
      footer={t("inv.aging.note", { n: days })}
      action={
        <ToggleGroup type="single" size="sm" value={metric} onValueChange={(v) => v && setMetric(v as "units" | "capital")} aria-label={t("inv.aging.title")} className="bg-muted rounded-lg p-0.5">
          <ToggleGroupItem value="units" className="data-[state=on]:bg-card rounded-md px-3 text-xs data-[state=on]:shadow-xs">{t("ov.trend.units")}</ToggleGroupItem>
          <ToggleGroupItem value="capital" className="data-[state=on]:bg-card rounded-md px-3 text-xs data-[state=on]:shadow-xs">{t("inv.capital")}</ToggleGroupItem>
        </ToggleGroup>
      }
    >
      <ChartContainer config={config} className="h-[300px] w-full">
        <BarChart data={rows} margin={{ left: 4, right: 12, top: 24 }}>
          <CartesianGrid vertical={false} strokeOpacity={0.6} />
          <XAxis dataKey="bucket" tickLine={false} axisLine={false} tickMargin={8} />
          <YAxis tickFormatter={(v: number) => (metric === "units" ? fmt.compact(v) : fmt.money(v))} tickLine={false} axisLine={false} width={metric === "units" ? 44 : 76} />
          <ChartTooltip
            cursor={{ fill: "var(--muted)", opacity: 0.5 }}
            content={({ active, payload }) => {
              const r = payload?.[0]?.payload as (typeof rows)[number] | undefined;
              return active && r ? (
                <div className="bg-background grid gap-0.5 rounded-lg border px-3 py-2 text-xs shadow-xl">
                  <p className="text-sm font-medium">{r.bucket}</p>
                  <p className="tabular">{t("inv.units", { n: fmt.num(r.units) })} · {fmt.money(r.capital_amt)}</p>
                  <p className="text-muted-foreground">{t("inv.aging.lines", { n: r.lines })}</p>
                </div>
              ) : null;
            }}
          />
          <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={72}>
            {rows.map((r) => <Cell key={r.bucket} fill={r.fill} />)}
            <LabelList dataKey="value" position="top" fontSize={11} fontWeight={600} className="fill-foreground tabular" formatter={(v: unknown) => label(Number(v))} />
          </Bar>
        </BarChart>
      </ChartContainer>
    </Panel>
  );
}

function StockVsDemand({ data }: { data: Health["stock_vs_demand"] }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const config = {
    healthy: { label: t("inv.pos.healthy"), color: POSITION_COLOR.healthy },
    below_reorder: { label: t("inv.pos.below"), color: POSITION_COLOR.below_reorder },
    overstocked: { label: t("inv.pos.over"), color: POSITION_COLOR.overstocked },
    stockout: { label: t("inv.pos.out"), color: "var(--destructive)" },
  } satisfies ChartConfig;
  const xmax = Math.max(1, ...data.points.map((p) => p.demand_forecast_30d), ...data.stocked_out.map((s) => s.demand_forecast_30d));
  const byPosition = (pos: keyof typeof POSITION_COLOR) => data.points.filter((p) => p.position === pos);
  const tip = (title: string, lines: string[]) => (
    <div className="bg-background grid gap-0.5 rounded-lg border px-3 py-2 text-xs shadow-xl">
      <p className="text-sm font-medium">{title}</p>
      {lines.map((l) => <p key={l} className="text-muted-foreground tabular">{l}</p>)}
    </div>
  );
  const legend = (
    <div className="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
      {(["healthy", "below_reorder", "overstocked"] as const).map((p) => (
        <span key={p} className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: POSITION_COLOR[p] }} />{config[p].label}</span>
      ))}
      {data.stocked_out.length > 0 && <span className="flex items-center gap-1.5"><span className="text-destructive text-sm leading-none">×</span>{t("inv.pos.out")}</span>}
    </div>
  );
  return (
    <Panel card title={t("inv.svd.title")} description={t("inv.svd.sub")} footer={legend}>
      <ChartContainer config={config} className="h-[300px] w-full">
        <ScatterChart margin={{ left: 4, right: 40, top: 12, bottom: 8 }}>
          <CartesianGrid strokeOpacity={0.5} />
          <XAxis type="number" dataKey="demand_forecast_30d" name={t("inv.svd.x")} domain={[0, xmax]} tickLine={false} axisLine={false} tickFormatter={(v: number) => fmt.num(v)} label={{ value: t("inv.svd.x"), position: "insideBottom", offset: -4, fontSize: 11, fill: "var(--muted-foreground)" }} height={44} />
          <YAxis type="number" dataKey="current_stock" name={t("inv.svd.y")} tickLine={false} axisLine={false} width={44} label={{ value: t("inv.svd.y"), angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted-foreground)" }} />
          <ZAxis type="number" dataKey="inventory_value_amt" range={[30, 260]} />
          {[data.healthy_low, data.healthy_high].map((days, i) => (
            <ReferenceLine
              key={days}
              segment={[{ x: 0, y: 0 }, { x: xmax, y: (xmax * days) / 30 }]}
              stroke="var(--muted-foreground)"
              strokeDasharray={i === 0 ? "2 4" : "6 4"}
              ifOverflow="hidden"
              label={{ value: t("inv.days", { n: days }), position: "right", fontSize: 10, fill: "var(--muted-foreground)" }}
            />
          ))}
          <ChartTooltip
            cursor={{ strokeDasharray: "3 3" }}
            content={({ active, payload }) => {
              const r = payload?.[0]?.payload as { brand: string; model: string; dealer_name: string; days_of_supply?: number; demand_forecast_30d: number; current_stock?: number } | undefined;
              if (!active || !r) return null;
              return tip(`${r.brand} ${r.model}`, [r.dealer_name, `${t("inv.svd.x")}: ${fmt.num(r.demand_forecast_30d)}`, r.current_stock === undefined ? t("inv.pos.out") : `${t("inv.svd.y")}: ${fmt.num(r.current_stock)} · ${t("inv.days", { n: fmt.num(r.days_of_supply ?? 0) })}`]);
            }}
          />
          <Scatter name="healthy" data={byPosition("healthy")} fill="var(--color-healthy)" fillOpacity={0.8} />
          <Scatter name="below_reorder" data={byPosition("below_reorder")} fill="var(--color-below_reorder)" fillOpacity={0.85} />
          <Scatter name="overstocked" data={byPosition("overstocked")} fill="var(--color-overstocked)" fillOpacity={0.85} />
          <Scatter name="stockout" data={data.stocked_out.map((s) => ({ ...s, current_stock: 0 }))} fill="var(--color-stockout)" shape="cross" legendType="cross" />
        </ScatterChart>
      </ChartContainer>
    </Panel>
  );
}

function Reorder({ rows }: { rows: Health["reorder"] }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  type Row = Health["reorder"][number];
  const cover = (r: Row) =>
    r.coverage.kind === "inbound"
      ? t("inv.cover.inbound", { n: r.coverage.units ?? 0 })
      : r.coverage.kind === "dealer_trade"
        ? t("inv.cover.trade", { store: r.coverage.store ?? "", n: r.coverage.units ?? 0 })
        : t("inv.cover.factory");
  const columns: Column<Row>[] = [
    { key: "dealer", header: t("inv.col.dealer"), cell: (r) => <span className="font-medium">{r.dealer}</span>, sort: (r) => r.dealer },
    { key: "vehicle", header: t("inv.col.vehicle"), cell: (r) => r.vehicle, sort: (r) => r.vehicle },
    { key: "hand", header: t("inv.col.on_hand"), align: "right", cell: (r) => fmt.num(r.on_hand), sort: (r) => r.on_hand },
    { key: "inbound", header: t("inv.col.inbound"), align: "right", cell: (r) => fmt.num(r.inbound), sort: (r) => r.inbound },
    { key: "point", header: t("inv.col.reorder_pt"), align: "right", cell: (r) => fmt.num(r.reorder_point), sort: (r) => r.reorder_point },
    { key: "short", header: t("inv.col.short"), align: "right", cell: (r) => fmt.num(r.net_short), sort: (r) => r.net_short },
    { key: "lead", header: t("inv.col.lead"), align: "right", cell: (r) => t("inv.days_short", { n: r.lead_time_days }), sort: (r) => r.lead_time_days },
    { key: "gp", header: t("inv.col.gp"), align: "right", cell: (r) => fmt.money(r.gp_at_risk, false), sort: (r) => r.gp_at_risk },
    { key: "cover", header: t("inv.col.coverage"), cell: cover },
    {
      key: "urgency",
      header: t("inv.col.urgency"),
      cell: (r) => (
        <div className="flex w-20 items-center gap-2">
          <Progress value={r.urgency} className="h-1.5" />
          <span className="tabular text-xs">{fmt.num(r.urgency)}</span>
        </div>
      ),
      sort: (r) => r.urgency,
    },
  ];
  return (
    <Panel
      card
      title={t("inv.reorder.title")}
      action={rows.length > 0 && <ExportButton onClick={() => downloadCsv("reorder_priorities.csv", columns.map((c) => c.header), rows.map((r) => [r.dealer, r.vehicle, r.on_hand, r.inbound, r.reorder_point, r.net_short, r.lead_time_days, r.gp_at_risk, cover(r), r.urgency]))} />}
    >
      {rows.length ? <DataTable columns={columns} rows={rows} rowKey={(r, i) => `${r.dealer}-${r.vehicle}-${i}`} initialSort={{ key: "urgency", dir: "desc" }} /> : <NoneNote text={t("inv.reorder.none")} />}
    </Panel>
  );
}

function AgedStock({ rows, days }: { rows: Health["aged"]; days: number }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  type Row = Health["aged"][number];
  const action = (r: Row) => (r.action.kind === "dealer_trade" ? t("inv.act.trade", { store: r.action.store ?? "" }) : t(`inv.act.${r.action.kind}`));
  const columns: Column<Row>[] = [
    { key: "dealer", header: t("inv.col.dealer"), cell: (r) => <span className="font-medium">{r.dealer}</span>, sort: (r) => r.dealer },
    { key: "vehicle", header: t("inv.col.vehicle"), cell: (r) => r.vehicle, sort: (r) => r.vehicle },
    { key: "units", header: t("inv.col.units"), align: "right", cell: (r) => fmt.num(r.units), sort: (r) => r.units },
    { key: "lot", header: t("inv.col.on_lot"), align: "right", cell: (r) => fmt.num(r.days_on_lot), sort: (r) => r.days_on_lot },
    { key: "dos", header: t("inv.col.dos"), align: "right", cell: (r) => fmt.num(r.days_of_supply), sort: (r) => r.days_of_supply },
    { key: "capital", header: t("inv.capital"), align: "right", cell: (r) => fmt.money(r.capital), sort: (r) => r.capital },
    { key: "burn", header: t("inv.col.burn"), align: "right", cell: (r) => fmt.money(r.monthly_burn, false), sort: (r) => r.monthly_burn },
    { key: "action", header: t("inv.col.action"), cell: action },
  ];
  return (
    <Panel
      card
      title={t("inv.aged.title", { n: days })}
      action={rows.length > 0 && <ExportButton onClick={() => downloadCsv("aged_inventory_actions.csv", columns.map((c) => c.header), rows.map((r) => [r.dealer, r.vehicle, r.units, r.days_on_lot, r.days_of_supply, r.capital, r.monthly_burn, action(r)]))} />}
    >
      {rows.length ? <DataTable columns={columns} rows={rows} rowKey={(r, i) => `${r.dealer}-${r.vehicle}-${i}`} initialSort={{ key: "capital", dir: "desc" }} /> : <NoneNote text={t("inv.aged.none", { n: days })} />}
    </Panel>
  );
}

function ExportButton({ onClick }: { onClick: () => void }) {
  const { t } = usePresentation();
  return (
    <Button variant="outline" size="sm" onClick={onClick}>
      <Download /> {t("app.export_csv")}
    </Button>
  );
}

function NoneNote({ text }: { text: string }) {
  return (
    <Alert>
      <CircleCheck className="text-success" />
      <AlertDescription>{text}</AlertDescription>
    </Alert>
  );
}
