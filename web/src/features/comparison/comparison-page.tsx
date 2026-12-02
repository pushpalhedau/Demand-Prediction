"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { FORECAST_STROKE, ForecastGradient } from "@/components/charts/forecast-marks";
import { valueTip } from "@/components/charts/tooltip";
import { PanelSkeleton } from "@/components/data/chart-card";
import { PageHeading } from "@/components/data/page-heading";
import { Section } from "@/components/data/section";
import { QueryBoundary } from "@/components/data/query-boundary";
import { EmptyState, ErrorState } from "@/components/data/states";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { ApiError } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { monthName } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, usePresentation } from "@/lib/session";
import type { Dimension, Measure, Tracking } from "@/lib/types";
import { useDrivers } from "./queries";
import { RevenueStory } from "./revenue-story";
import { WatchPanel } from "./watch-panel";

export function ComparisonPage() {
  const { t } = usePresentation();
  const { filters } = useFilters();
  const [measure, setMeasure] = useState<Measure>("units");
  const [dimension, setDimension] = useState<Dimension>("store");
  const brandLocked = Boolean(filters.brand);
  const effective: Dimension = brandLocked ? "store" : dimension;
  const query = useDashboardQuery<Tracking>("cmp-tracking", "/api/comparison/tracking", { params: { measure } });

  const measureToggle = (
    <ToggleGroup type="single" variant="outline" size="sm" value={measure} onValueChange={(v) => v && setMeasure(v as Measure)} aria-label={t("cmp.measure")}>
      <ToggleGroupItem value="units">{t("sa.fc.units")}</ToggleGroupItem>
      <ToggleGroupItem value="revenue">{t("sa.fc.revenue")}</ToggleGroupItem>
    </ToggleGroup>
  );
  const dimensionToggle = (
    <ToggleGroup type="single" variant="outline" size="sm" value={effective} disabled={brandLocked} onValueChange={(v) => v && setDimension(v as Dimension)} aria-label={t("cmp.break_down")}>
      <ToggleGroupItem value="store">{t("cmp.dim.store")}</ToggleGroupItem>
      <ToggleGroupItem value="brand">{t("cmp.dim.brand")}</ToggleGroupItem>
      <ToggleGroupItem value="category">{t("cmp.dim.category")}</ToggleGroupItem>
    </ToggleGroup>
  );

  if (query.isError) {
    return (
      <div className="space-y-6">
        <PageHeading eyebrow={t("tab.comparison")} headline={t("tab.comparison")} actions={measureToggle} />
        <ErrorState message={query.error.message} reference={query.error instanceof ApiError ? query.error.reference : undefined} />
      </div>
    );
  }
  if (!query.data) {
    return (
      <div className="space-y-8">
        <PageHeading eyebrow={t("tab.comparison")} headline={t("cmp.subtitle")} actions={measureToggle} />
        <PanelSkeleton height={260} />
        <PanelSkeleton height={420} />
      </div>
    );
  }
  const d = query.data;
  if (d.status !== "ok" || !d.rows || !d.year) {
    return (
      <div className="space-y-8">
        <PageHeading eyebrow={t("tab.comparison")} headline={d.status === "no_sales" ? t("cmp.no_sales") : t("cmp.no_history")} actions={measureToggle} />
      </div>
    );
  }
  return (
    <div className="space-y-8">
      <Heading data={d} measure={measure} toggle={measureToggle} />
      <WatchPanel measure={measure} dimension={effective} toggle={dimensionToggle} />
      <YearChart data={d} measure={measure} />
      <RevenueStory />
      <Bars measure={measure} dimension={effective} />
    </div>
  );
}

function Heading({ data: d, measure, toggle }: { data: Tracking; measure: Measure; toggle: React.ReactNode }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const year = d.year!;
  const isUnits = measure === "units";
  const total = (v: number) => (isUnits ? fmt.num(v) : fmt.money(v));
  const word = isUnits ? t("cmp.word.units") : t("cmp.word.revenue");
  const booked = d.rows!.reduce((sum, r) => sum + (r.booked ?? 0), 0);
  const pct = d.projected_yoy_pct;
  const headline =
    pct == null || d.projected_total === undefined
      ? t("cmp.head.plain", { total: total(booked), word, year })
      : t(d.has_forecast ? "cmp.head.proj" : "cmp.head.done", { year, total: total(d.projected_total), word, pct: fmt.pct(pct, 1, true), prev: year - 1 });
  return (
    <>
      <PageHeading eyebrow={t("tab.comparison")} headline={headline} actions={toggle} />
      {d.comparable === false && <p className="text-foreground bg-warning/15 rounded-md px-3 py-2 text-sm">{t("cmp.not_comparable", { label: d.windows?.cur_label ?? "" })}</p>}
    </>
  );
}

export function YearChart({ data: d, measure }: { data: Tracking; measure: Measure }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const year = d.year!;
  const rows = d.rows!.map((r) => ({ ...r, label: monthName(r.month, lang) }));
  const isUnits = measure === "units";
  const exact = (v: number) => (isUnits ? fmt.num(v) : fmt.money(v, false));

  const config = {
    last_year: { label: String(year - 1), color: "var(--chart-4)" },
    booked: { label: t("cmp.booked", { year }), color: "var(--chart-1)" },
    forecast: { label: t("cmp.forecast", { year }), color: "var(--brand-to)" },
  } satisfies ChartConfig;

  return (
    <ChartFrame
      headline={t("cmp.chart.head", { year, prev: year - 1 })}
      description={
        <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="flex items-center gap-1.5"><span className="bg-chart-4 h-0.5 w-4 rounded-full" />{year - 1}</span>
          <span className="flex items-center gap-1.5"><span className="bg-chart-1 h-0.5 w-4 rounded-full" />{t("cmp.booked", { year })}</span>
          {d.has_forecast && <span className="flex items-center gap-1.5"><span className="brand-gradient h-0.5 w-4 rounded-full" />{t("cmp.forecast", { year })}</span>}
        </span>
      }
      csv={{ filename: `${measure}_year_over_year.csv`, headers: [t("ov.export.month"), String(year - 1), t("cmp.booked", { year }), t("cmp.forecast", { year })], rows: rows.map((r) => [r.label, r.last_year, r.booked, r.forecast]) }}
    >
      {(height) => (
        <ChartContainer config={config} className="w-full" style={{ height }}>
          <LineChart data={rows} margin={{ left: 0, right: 16, top: 12 }}>
            <ForecastGradient />
            <CartesianGrid vertical={false} strokeOpacity={0.6} />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={10} />
            <YAxis tickFormatter={(v: number) => (isUnits ? fmt.compact(v) : fmt.money(v))} tickLine={false} axisLine={false} width={isUnits ? 52 : 88} />
            <ChartTooltip cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }} content={<ChartTooltipContent formatter={valueTip(config, (v) => exact(v))} />} />
            <Line dataKey="last_year" stroke="var(--color-last_year)" strokeWidth={2} strokeDasharray="2 4" dot={{ r: 2.5 }} connectNulls isAnimationActive={false} />
            <Line dataKey="booked" stroke="var(--color-booked)" strokeWidth={2.5} dot={{ r: 3 }} connectNulls />
            {d.has_forecast && <Line dataKey="forecast" stroke={FORECAST_STROKE} strokeWidth={2.75} strokeLinecap="round" dot={{ r: 2.5, fill: "var(--brand-to)", strokeWidth: 0 }} connectNulls />}
          </LineChart>
        </ChartContainer>
      )}
    </ChartFrame>
  );
}

/** The biggest gains and drops against the group, a few each side. */
export function Bars({ measure, dimension }: { measure: Measure; dimension: Dimension }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const query = useDrivers(measure, dimension);
  const dimensionLabel = { store: t("cmp.dim.store"), brand: t("cmp.dim.brand"), category: t("cmp.dim.category") }[dimension];
  const formatValue = (v: number) => (measure === "units" ? fmt.compact(v) : fmt.money(v));
  const signed = (v: number) => `${v >= 0 ? "+" : "−"}${formatValue(Math.abs(v))}`;

  return (
    <Section title={t("cmp.drivers.title", { dim: dimensionLabel.toLowerCase() })} description={t("cmp.drivers.caption")}>
      <QueryBoundary query={query} skeleton={<PanelSkeleton height={340} />}>
        {(d) => {
          if (d.status !== "ok" || !d.rows) return <EmptyState title={t("cmp.no_prior")} />;
          const config = { specific: { label: d.specific_label ?? "", color: "var(--chart-1)" } } satisfies ChartConfig;
          const rows = d.rows.map((r) => ({ ...r, fill: r.specific >= 0 ? "var(--success)" : "var(--destructive)" }));
          return (
            <ChartContainer config={config} className="w-full" style={{ height: Math.max(220, 32 * rows.length + 60) }}>
              <BarChart data={rows} layout="vertical" margin={{ left: 0, right: 24, top: 8 }}>
                <CartesianGrid horizontal={false} strokeOpacity={0.6} />
                <XAxis type="number" tickFormatter={(v: number) => formatValue(v)} tickLine={false} axisLine={false} />
                <YAxis dataKey="name" type="category" tickLine={false} axisLine={false} width={200} interval={0} tick={{ fontSize: 12 }} />
                <ReferenceLine x={0} stroke="var(--muted-foreground)" />
                <ChartTooltip
                  cursor={{ fill: "var(--muted)", opacity: 0.5 }}
                  content={
                    <ChartTooltipContent
                      hideLabel
                      formatter={(_, __, item) => {
                        const r = item.payload as (typeof rows)[number];
                        return (
                          <div className="grid gap-1">
                            <p className="font-medium">{r.name}</p>
                            <p className="text-muted-foreground">
                              {d.specific_label}: <span className="text-foreground tabular">{signed(r.specific)}</span>
                            </p>
                            <p className="text-muted-foreground">
                              {t("cmp.total_change")}: <span className="text-foreground tabular">{signed(r.total)}</span>
                            </p>
                          </div>
                        );
                      }}
                    />
                  }
                />
                <Bar dataKey="specific" radius={3} barSize={16} isAnimationActive={false}>
                  {rows.map((r) => (
                    <Cell key={r.name} fill={r.fill} />
                  ))}
                </Bar>
              </BarChart>
            </ChartContainer>
          );
        }}
      </QueryBoundary>
    </Section>
  );
}
