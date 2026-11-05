"use client";

import { useMemo, type ReactNode } from "react";
import { Bar, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceDot, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { bridge, joinSeries } from "@/components/charts/series";
import { valueTip } from "@/components/charts/tooltip";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { Section } from "@/components/data/section";
import { ErrorState } from "@/components/data/states";
import { Skeleton } from "@/components/ui/skeleton";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { ApiError } from "@/lib/api";
import { formatMonth } from "@/lib/format";
import { useFormat, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { Glance as GlanceData, Point } from "@/lib/types";
import { useGlance } from "./queries";

const sum = (points: Point[]) => points.reduce((total, p) => total + (p.y ?? 0), 0);
const last = <T,>(items: T[], n: number) => items.slice(Math.max(0, items.length - n));

export function Glance({ nav }: { nav: ReactNode }) {
  const query = useGlance();
  const { t } = usePresentation();

  if (query.isError) {
    return (
      <div className="space-y-6">
        {nav}
        <ErrorState message={query.error.message} reference={query.error instanceof ApiError ? query.error.reference : undefined} />
      </div>
    );
  }
  if (!query.data) {
    return (
      <div className="space-y-6">
        {nav}
        <Skeleton className="h-24 w-full max-w-3xl" />
        <Skeleton className="h-32 w-full" />
        <PanelSkeleton height={380} />
      </div>
    );
  }

  const data = query.data;
  return (
    <div className="space-y-5">
      {nav}
      <Hero data={data} />
      <Trend data={data} />
      <div className="grid gap-5 lg:grid-cols-[3fr_2fr]">
        <Mix title={t("ov.mix.category")} rows={data.by_category.map((c) => ({ name: c.vehicle_category, value: c.sales }))} cols="sm:grid-cols-4" />
        <Mix title={t("ov.mix.fuel")} rows={data.by_fuel.map((f) => ({ name: f.fuel_type, value: f.sales }))} cols="sm:grid-cols-2" />
      </div>
      <Stores data={data} />
    </div>
  );
}

type Chip = { text: string; tone: "positive" | "negative" } | null;

function Delta({ chip }: { chip: Chip }) {
  if (!chip) return null;
  const Icon = chip.tone === "negative" ? ArrowDownRight : ArrowUpRight;
  return (
    <span className={cn("tabular inline-flex items-center gap-0.5 text-xs font-medium", chip.tone === "positive" ? "text-success" : "text-destructive")}>
      <Icon className="size-3" aria-hidden />
      {chip.text}
    </span>
  );
}

/** Total revenue as a coloured lead card, with the other headline figures listed beside it. */
function Hero({ data }: { data: GlanceData }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const k = data.kpis;
  const pts = (d: number | null): Chip => (d === null ? null : { text: `${fmt.pct(d, 1, true).replace(/\s?%$/, "")} ${t("ov.pts")}`, tone: d >= 0 ? "positive" : "negative" });
  const rel = (d: number | null): Chip => (d === null ? null : { text: fmt.pct(d, 1, true), tone: d >= 0 ? "positive" : "negative" });
  const prior = k.total_revenue_delta === null ? null : k.total_revenue / (1 + k.total_revenue_delta / 100);
  const vs = t("ov.vs_last_year");

  const rows: { label: string; sub?: string; value: string; delta: Chip; bullet?: { value: number; target: number } }[] = [
    { label: t("ov.kpi.units"), sub: vs, value: fmt.num(k.total_sales), delta: rel(k.total_sales_delta) },
    k.target_attainment_pct === null
      ? { label: t("ov.kpi.attainment"), sub: t("ov.kpi.no_targets"), value: t("val.na"), delta: null }
      : {
          label: t("ov.kpi.attainment"),
          sub: t("ov.kpi.attainment_sub", { actual: fmt.num(k.ttm_units), target: fmt.num(k.annual_target) }),
          value: fmt.pct(k.target_attainment_pct, 0),
          delta: pts(k.target_attainment_delta),
          bullet: { value: k.target_attainment_pct, target: 100 },
        },
    { label: t("ov.kpi.penetration"), sub: vs, value: fmt.pct(k.finance_lease_penetration, 0), delta: pts(k.finance_lease_penetration_delta) },
  ];

  return (
    <div className="grid gap-5 lg:grid-cols-[5fr_8fr]">
      <div className="flex flex-col justify-between gap-6 rounded-2xl bg-[oklch(0.78_0.12_240)] p-6 text-white shadow-xs">
        <p className="text-sm font-medium">{t("ov.kpi.revenue")}</p>
        <div className="space-y-3">
          <p className="font-heading tabular text-4xl leading-none font-semibold tracking-[-0.02em]">{fmt.money(k.total_revenue)}</p>
          <p className="flex flex-wrap items-center gap-2 text-xs">
            {k.total_revenue_delta !== null && (
              <span className="tabular inline-flex items-center gap-0.5 rounded-full border border-white/70 px-2 py-0.5 font-medium">
                {k.total_revenue_delta < 0 ? <ArrowDownRight className="size-3" aria-hidden /> : <ArrowUpRight className="size-3" aria-hidden />}
                {fmt.pct(k.total_revenue_delta, 1, true)}
              </span>
            )}
            <span>
              {vs}
              {prior !== null && ` · ${fmt.money(prior)}`}
            </span>
          </p>
        </div>
      </div>
      <div className="bg-card divide-y rounded-2xl border px-6 shadow-xs">
        {rows.map((r) => (
          <div key={r.label} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-4 sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_6rem_5rem]">
            <div className="min-w-0">
              <p className="text-sm font-medium">{r.label}</p>
              {r.sub && <p className="text-muted-foreground text-xs">{r.sub}</p>}
            </div>
            <div className="hidden sm:block">{r.bullet && <TargetBar {...r.bullet} label={t("ov.target")} />}</div>
            <div className="hidden sm:block">
              <Delta chip={r.delta} />
            </div>
            <p className="font-heading tabular text-right text-xl font-semibold">{r.value}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function TargetBar({ value, target, label }: { value: number; target: number; label: string }) {
  const max = Math.max(target * 1.25, value * 1.05);
  const at = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  return (
    <div role="img" aria-label={`${label}: ${target}`} className="relative pt-3">
      <span className="text-muted-foreground absolute top-0 -translate-x-1/2 text-[10px]" style={{ left: at(target) }}>
        {label}
      </span>
      <div className="bg-muted relative h-1 rounded-full">
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: at(value), background: "linear-gradient(90deg, var(--brand-from), var(--brand-to))" }} />
        <div className="bg-foreground absolute -inset-y-1 w-px" style={{ left: at(target) }} />
      </div>
    </div>
  );
}

function Trend({ data }: { data: GlanceData }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const tr = data.trend;

  const model = useMemo(() => {
    const rev = tr.revenue ?? [];
    if (!rev.length) return null;
    const proj = tr.revenue_projection ?? [];
    const rows = joinSeries({ revenue: rev, revenueProj: bridge(rev, proj), units: tr.units, unitsProj: tr.units_projection });
    const peak = rev.reduce((best, p) => ((p.y ?? 0) > (best.y ?? 0) ? p : best), rev[0]!);
    const handover = rev[rev.length - 1]!;
    const end = proj[proj.length - 1];
    const lastSix = sum(last(rev, 6));
    const nextSix = sum(proj.slice(0, 6));
    return { rows, peak, handover, end, outlook: lastSix ? (nextSix / lastSix - 1) * 100 : null };
  }, [tr]);

  if (!model) return null;
  const config = {
    revenue: { label: t("ov.trend.revenue"), color: "var(--chart-1)" },
    revenueProj: { label: t("ov.trend.revenue_proj"), color: "var(--brand-to)" },
    units: { label: t("ov.trend.units"), color: "var(--muted-foreground)" },
    unitsProj: { label: `${t("ov.trend.units")} (${t("ov.trend.projection")})`, color: "var(--muted-foreground)" },
  } satisfies ChartConfig;

  const headline =
    model.outlook === null
      ? t("ov.trend.title")
      : t("ov.chart.head", { month: formatMonth(model.peak.x, lang), peak: fmt.money(model.peak.y), pct: fmt.pct(model.outlook, 1, true) });

  const key = (
    <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
      <span className="flex items-center gap-1.5"><span className="bg-chart-1 h-0.5 w-4 rounded-full" />{t("ov.trend.revenue")}</span>
      <span className="flex items-center gap-1.5"><span className="brand-gradient h-0.5 w-4 rounded-full" />{t("ov.trend.revenue_proj")}</span>
      <span className="flex items-center gap-1.5"><span className="bg-muted-foreground/30 h-2.5 w-2 rounded-[1px]" />{t("ov.trend.units")}</span>
    </span>
  );

  return (
    <ChartFrame
      card
      headline={headline}
      description={key}
      csv={{
        filename: "revenue_and_units_trend.csv",
        headers: [t("ov.export.month"), t("ov.trend.revenue"), t("ov.trend.revenue_proj"), t("ov.trend.units"), `${t("ov.trend.units")} (${t("ov.trend.projection")})`],
        rows: model.rows.map((r) => [r.x, r.revenue, r.revenueProj, r.units, r.unitsProj]),
      }}
    >
      {(height) => (
        <ChartContainer config={config} className="w-full" style={{ height }}>
          <ComposedChart data={model.rows} margin={{ left: 0, right: 84, top: 22, bottom: 0 }}>
            <CartesianGrid vertical={false} strokeOpacity={0.6} />
            <XAxis dataKey="x" tickFormatter={(v: string) => formatMonth(v, lang)} tickLine={false} axisLine={false} minTickGap={40} tickMargin={10} />
            <YAxis yAxisId="rev" tickFormatter={(v: number) => fmt.money(v)} tickLine={false} axisLine={false} width={88} tickCount={5} />
            <YAxis yAxisId="units" orientation="right" hide />
            <ChartTooltip
              cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }}
              content={
                <ChartTooltipContent
                  labelFormatter={(_, p) => formatMonth(String(p?.[0]?.payload?.x ?? ""), lang)}
                  formatter={valueTip(config, (v, key) => (key.startsWith("revenue") ? fmt.money(v, false) : fmt.num(v)))}
                />
              }
            />
            {model.end && (
              <ReferenceArea
                yAxisId="rev"
                x1={model.handover.x}
                x2={model.end.x}
                fill="var(--brand-to)"
                fillOpacity={0.14}
                stroke="none"
                ifOverflow="visible"
                label={{ value: t("ov.trend.forecast"), position: "insideTop", fill: "var(--brand-to)", fontSize: 10, fontWeight: 600, letterSpacing: "0.08em" }}
              />
            )}
            <Bar yAxisId="units" dataKey="units" fill="var(--color-units)" fillOpacity={0.16} radius={[1.5, 1.5, 0, 0]} />
            <Bar yAxisId="units" dataKey="unitsProj" fill="var(--color-unitsProj)" fillOpacity={0.07} radius={[1.5, 1.5, 0, 0]} />
            <Line yAxisId="rev" dataKey="revenue" type="monotone" stroke="var(--color-revenue)" strokeWidth={2.25} dot={false} activeDot={{ r: 4 }} connectNulls />
            <Line yAxisId="rev" dataKey="revenueProj" type="monotone" stroke="var(--brand-to)" strokeWidth={2.25} strokeDasharray="4 4" strokeLinecap="round" dot={false} activeDot={{ r: 4 }} connectNulls />
            <ReferenceDot
              yAxisId="rev"
              x={model.peak.x}
              y={model.peak.y ?? 0}
              r={4}
              fill="var(--card)"
              stroke="var(--chart-1)"
              strokeWidth={2}
              ifOverflow="visible"
              label={{ value: t("ov.peak", { month: formatMonth(model.peak.x, lang) }), position: "top", fill: "var(--foreground)", fontSize: 11, fontWeight: 600 }}
            />
            {model.end && (
              <ReferenceDot
                yAxisId="rev"
                x={model.end.x}
                y={model.end.y ?? 0}
                r={3.5}
                fill="var(--brand-to)"
                stroke="var(--card)"
                strokeWidth={1.5}
                ifOverflow="visible"
                label={{ value: fmt.money(model.end.y), position: "right", fill: "var(--foreground)", fontSize: 12, fontWeight: 600 }}
              />
            )}
          </ComposedChart>
        </ChartContainer>
      )}
    </ChartFrame>
  );
}

function Mix({ title, rows, cols }: { title: string; rows: { name: string; value: number }[]; cols: string }) {
  const { t, tv } = usePresentation();
  const fmt = useFormat();
  const total = rows.reduce((sum, r) => sum + r.value, 0) || 1;
  const sorted = [...rows].sort((a, b) => b.value - a.value);
  return (
    <Section card title={title}>
      <ul className={cn("grid grid-cols-2 gap-3", cols)}>
        {sorted.map((r) => {
          const share = (r.value / total) * 100;
          return (
            <li key={r.name} className="bg-card border-border space-y-1.5 rounded-lg border p-3">
              <p className="text-primary text-[10px] font-medium tracking-[0.08em] uppercase">{tv(r.name)}</p>
              <p className="font-heading tabular text-xl leading-none font-semibold">{fmt.pct(share, 1)}</p>
              <p className="text-muted-foreground tabular text-[11px]">{t("val.units", { v: fmt.num(r.value) })}</p>
              <div className="bg-muted h-1 rounded-full">
                <div className="h-full rounded-full" style={{ width: `${share}%`, background: "linear-gradient(90deg, var(--brand-from), var(--brand-to))" }} />
              </div>
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

/** Top stores as lollipop rows: a line to a dot, with one continuous dashed vertical at the group average. */
function Stores({ data }: { data: GlanceData }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const rows = [...data.stores].sort((a, b) => b.units - a.units);
  const avg = data.store_average_units;
  const max = Math.max(1, ...rows.map((r) => r.units), avg ?? 0) * 1.02;
  const at = (v: number) => `${(v / max) * 100}%`;
  const cols = "grid-cols-[minmax(0,7rem)_minmax(0,1fr)_9rem] sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_11rem]";
  return (
    <Section card title={t("ov.store.title")} description={t("ov.store.caption")}>
      <div className="relative">
        {avg !== null && (
          <div className={cn("pointer-events-none absolute inset-0 grid gap-x-4", cols)} aria-hidden>
            <div />
            <div className="relative">
              <div className="border-foreground/40 absolute inset-y-0 border-l border-dashed" style={{ left: at(avg) }} />
            </div>
            <div />
          </div>
        )}
        <ol>
          {rows.map((s, i) => (
            <li key={`${s.dealer_name}-${s.city}`} className={cn("grid items-stretch gap-x-4", cols)}>
              <div className="min-w-0 py-3">
                <p className="truncate text-sm font-semibold">{s.dealer_name}</p>
                <p className="text-muted-foreground truncate text-xs">{s.city}</p>
              </div>
              <div className="relative">
                <div className="bg-border/60 absolute inset-x-0 top-1/2 h-px -translate-y-1/2" />
                <div className="absolute top-1/2 left-0 h-px -translate-y-1/2" style={{ width: at(s.units), background: "linear-gradient(90deg, var(--brand-from), var(--brand-to))" }} />
                <span
                  className={cn("absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full", i === 0 ? "bg-[var(--brand-to)]" : "bg-[var(--brand-from)]")}
                  style={{ left: at(s.units) }}
                />
              </div>
              <div className="tabular flex items-center justify-end gap-3 text-right">
                <span className="text-sm font-semibold">{t("val.units", { v: fmt.num(s.units) })}</span>
                <span className="text-muted-foreground hidden w-16 text-xs sm:inline">{fmt.money(s.revenue)}</span>
              </div>
            </li>
          ))}
        </ol>
      </div>
      {avg !== null && (
        <p className="text-muted-foreground mt-3 flex items-center gap-2 text-xs">
          <span className="border-foreground/40 h-3 border-l border-dashed" aria-hidden />
          {t("ov.store.group_avg", { v: fmt.num(avg) })}
        </p>
      )}
    </Section>
  );
}
