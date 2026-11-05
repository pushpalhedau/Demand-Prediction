"use client";

import { ArrowDownRight, ArrowUpRight, Check } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { FORECAST_STROKE, ForecastGradient } from "@/components/charts/forecast-marks";
import { bridge, joinSeries } from "@/components/charts/series";
import { valueTip } from "@/components/charts/tooltip";
import { PanelSkeleton } from "@/components/data/chart-card";
import { ConfidenceMeter } from "@/components/data/insight";
import { Section } from "@/components/data/section";
import { EmptyState, ErrorState } from "@/components/data/states";
import { Skeleton } from "@/components/ui/skeleton";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { ApiError } from "@/lib/api";
import { formatMonth } from "@/lib/format";
import { useFormat, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { Play } from "@/lib/types";
import { useRecommendations } from "./queries";

const GRADIENT = "linear-gradient(90deg, var(--brand-from), var(--brand-to))";

/** The server writes each play as reasoning plus, where it has one, a trailing "Fix: …" action. */
function splitFix(detail: string): { reason: string; fix: string | null } {
  const at = detail.search(/\bFix:\s*/);
  if (at < 0) return { reason: detail, fix: null };
  return { reason: detail.slice(0, at).trim(), fix: detail.slice(at).trim() };
}

export function Recommendations({ nav }: { nav: ReactNode }) {
  const query = useRecommendations();
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const data = query.data;

  const chart = useMemo(() => {
    const history = data?.landing.history ?? [];
    const projection = data?.landing.projection ?? [];
    if (!history.length || !projection.length) return null;
    const rows = joinSeries({ actual: history, projected: bridge(history, projection) });
    const target = data?.landing.annual_target ?? 0;
    return { rows, handover: history[history.length - 1]!, end: projection[projection.length - 1]!, monthlyTarget: target ? target / 12 : null };
  }, [data]);

  if (query.isError) {
    return (
      <div className="space-y-6">
        {nav}
        <ErrorState message={t("ov.rec.unavailable")} reference={query.error instanceof ApiError ? query.error.reference : undefined} />
      </div>
    );
  }
  if (!data) {
    return (
      <div className="space-y-6">
        {nav}
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-32 w-full" />
        <PanelSkeleton height={320} />
      </div>
    );
  }

  const { landing, plays } = data;
  const att = landing.attainment_pct ?? null;
  const gap = landing.unit_gap ?? 0;
  const short = gap > 0;
  const atStake = plays.reduce((sum, p) => sum + p.impact_amt, 0);

  const config = {
    actual: { label: t("ov.rec.chart.actual"), color: "var(--chart-4)" },
    projected: { label: t("ov.rec.chart.projected"), color: "var(--brand-to)" },
  } satisfies ChartConfig;

  const key = (
    <div className="space-y-2">
      <p>{t("ov.rec.chart.caption")}</p>
      <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="flex items-center gap-1.5"><span className="bg-chart-4 h-0.5 w-4 rounded-full" />{t("ov.rec.chart.actual")}</span>
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded-full" style={{ background: GRADIENT }} />{t("ov.rec.chart.projected")}</span>
        {chart?.monthlyTarget && <span className="flex items-center gap-1.5"><span className="border-muted-foreground w-4 border-t border-dashed" />{t("ov.rec.chart.plan_key")}</span>}
      </span>
    </div>
  );

  return (
    <div className="space-y-5">
      {nav}

      <div className="bg-card grid gap-6 rounded-2xl border p-6 shadow-xs lg:grid-cols-[minmax(0,1fr)_minmax(0,16rem)] lg:gap-0">
        <div className="min-w-0 space-y-4 lg:pr-8">
          {att === null ? (
            <p className="font-heading text-lg font-semibold">{t("ov.rec.head_noplan", { n: plays.length, value: fmt.money(atStake) })}</p>
          ) : (
            <>
              <p className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="font-heading text-lg font-semibold tracking-[-0.01em]">{t("ov.rec.landing_head", { pct: fmt.num(att) })}</span>
                <span className={cn("tabular inline-flex items-center gap-0.5 text-xs font-medium", short ? "text-destructive" : "text-success")}>
                  {short ? <ArrowDownRight className="size-3" aria-hidden /> : <ArrowUpRight className="size-3" aria-hidden />}
                  {short ? "−" : "+"}{fmt.num(Math.abs(gap))} {t("ov.trend.units").toLowerCase()}
                </span>
              </p>
              <PlanBar value={att} label={t("ov.target")} />
            </>
          )}
        </div>
        <div className="space-y-1.5 border-t pt-5 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8">
          <p className="font-heading tabular text-2xl leading-none font-semibold tracking-[-0.02em]">{fmt.money(atStake)}</p>
          <p className="text-muted-foreground text-xs">{t("ov.rec.value_across", { n: plays.length })}</p>
          {att !== null && (
            <p className={cn("flex items-center gap-1.5 pt-1 text-xs font-medium", short ? "text-destructive" : "text-success")}>
              {short ? <ArrowDownRight className="size-3.5" aria-hidden /> : <Check className="size-3.5" aria-hidden />}
              {short ? `${t("ov.rec.extra_val", { v: fmt.num(landing.gap_per_store_month ?? 0) })} · ${t("ov.rec.extra_sub")}` : t("ov.rec.no_extra")}
            </p>
          )}
          {att !== null && <p className="text-muted-foreground text-xs">{t("ov.rec.landing_money", { money: fmt.money(Math.abs(gap) * data.gross_per_unit) })}</p>}
        </div>
      </div>

      <Section card title={t("ov.rec.next.title")} description={t("ov.rec.next.caption")}>
        {plays.length ? (
          <div className="space-y-3">
            {plays.map((p, i) => (
              <PlayCard key={`${p.title}-${i}`} play={p} total={atStake} />
            ))}
          </div>
        ) : (
          <EmptyState title={t("ov.rec.on_track")}>{t("ov.rec.none")}</EmptyState>
        )}
      </Section>

      {chart && (
        <ChartFrame
          card
          headline={att === null ? t("ov.rec.chart.title") : t("ov.rec.chart.head", { pct: fmt.num(att) })}
          description={key}
          csv={{
            filename: "where_the_year_lands.csv",
            headers: [t("ov.export.month"), t("ov.rec.chart.actual"), t("ov.rec.chart.projected")],
            rows: chart.rows.map((r) => [r.x, r.actual, r.projected]),
          }}
        >
          {(height) => (
            <ChartContainer config={config} className="w-full" style={{ height }}>
              <LineChart data={chart.rows} margin={{ left: 0, right: 64, top: 24 }}>
                <ForecastGradient />
                <CartesianGrid vertical={false} strokeOpacity={0.6} />
                <XAxis dataKey="x" tickFormatter={(v: string) => formatMonth(v, lang)} tickLine={false} axisLine={false} minTickGap={40} tickMargin={10} />
                <YAxis tickFormatter={(v: number) => fmt.num(v)} tickLine={false} axisLine={false} width={52} domain={["auto", "auto"]} />
                <ChartTooltip
                  cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }}
                  content={<ChartTooltipContent labelFormatter={(_, p) => formatMonth(String(p?.[0]?.payload?.x ?? ""), lang)} formatter={valueTip(config, (v) => `${fmt.num(v)} ${t("ov.trend.units").toLowerCase()}`)} />}
                />
                {chart.monthlyTarget && (
                  <ReferenceLine
                    y={chart.monthlyTarget}
                    stroke="var(--muted-foreground)"
                    strokeOpacity={0.7}
                    strokeDasharray="4 4"
                    label={{ value: `${t("ov.rec.chart.plan_key")} ${fmt.num(chart.monthlyTarget)}`, position: "insideBottomRight", fill: "var(--muted-foreground)", fontSize: 11 }}
                  />
                )}
                <ReferenceLine
                  x={chart.handover.x}
                  stroke="var(--muted-foreground)"
                  strokeOpacity={0.5}
                  label={{ value: t("ov.rec.today"), position: "top", fill: "var(--muted-foreground)", fontSize: 10, letterSpacing: "0.08em" }}
                />
                <Line dataKey="actual" type="monotone" stroke="var(--color-actual)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                <Line dataKey="projected" type="monotone" stroke={FORECAST_STROKE} strokeWidth={2.5} strokeLinecap="round" dot={false} activeDot={{ r: 4 }} connectNulls />
                <ReferenceDot x={chart.handover.x} y={chart.handover.y ?? 0} r={3.5} fill="var(--card)" stroke="var(--chart-4)" strokeWidth={1.5} ifOverflow="visible" />
                <ReferenceDot
                  x={chart.end.x}
                  y={chart.end.y ?? 0}
                  r={3.5}
                  fill="var(--brand-to)"
                  stroke="var(--card)"
                  strokeWidth={1.5}
                  ifOverflow="visible"
                  label={{ value: fmt.num(chart.end.y), position: "right", fill: "var(--foreground)", fontSize: 12, fontWeight: 600 }}
                />
              </LineChart>
            </ChartContainer>
          )}
        </ChartFrame>
      )}
    </div>
  );
}

/** Progress to plan on a 0–125% scale, with the 100% mark labelled. */
function PlanBar({ value, label }: { value: number; label: string }) {
  const max = Math.max(125, Math.ceil(value / 5) * 5 + 5);
  const at = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  return (
    <div role="img" aria-label={`${label}: 100%`}>
      <div className="bg-muted relative h-1.5 rounded-full">
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: at(value), background: GRADIENT }} />
        <div className="bg-foreground absolute -inset-y-1 w-px" style={{ left: at(100) }} />
      </div>
      <div className="text-muted-foreground tabular relative mt-1.5 h-3 text-[10px]">
        <span className="absolute left-0">0</span>
        <span className="absolute -translate-x-1/2 tracking-[0.08em] uppercase" style={{ left: at(100) }}>{label}</span>
        <span className="absolute right-0">{max}%</span>
      </div>
    </div>
  );
}

function PlayCard({ play: p, total }: { play: Play; total: number }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const { reason, fix } = splitFix(p.detail);
  const share = total ? (p.impact_amt / total) * 100 : 0;
  return (
    <article className="bg-card border-border grid gap-4 rounded-lg border p-4 sm:grid-cols-[minmax(0,1fr)_13rem] sm:gap-6">
      <div className="min-w-0 space-y-2">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] font-semibold tracking-[0.08em] uppercase">
          <span className="size-1.5 rounded-full" style={{ background: p.accent }} aria-hidden />
          <span style={{ color: p.accent }}>{p.category}</span>
          <span className="text-muted-foreground/60" aria-hidden>·</span>
          <span className="normal-case tracking-normal"><ConfidenceMeter level={p.confidence} label={t("ov.rec.confidence", { level: t(`conf.${p.confidence}`) })} /></span>
        </p>
        <h3 className="font-heading text-[15px] leading-snug font-semibold text-balance">{p.title}</h3>
        <p className="text-muted-foreground text-sm leading-relaxed">{reason}</p>
        {fix && <p className="bg-muted text-foreground/80 inline-block rounded-md px-2.5 py-1 text-xs">{fix}</p>}
      </div>
      <div className="space-y-1.5 sm:border-l sm:pl-6">
        <p className="font-heading tabular text-success text-2xl leading-none font-semibold tracking-[-0.02em]">{fmt.money(p.impact_amt)}</p>
        <p className="text-muted-foreground text-xs">{t("ov.rec.est_value")}</p>
        <div className="bg-muted mt-2 h-1 rounded-full">
          <div className="h-full rounded-full" style={{ width: `${Math.min(100, share)}%`, background: GRADIENT }} />
        </div>
        <p className="text-muted-foreground tabular text-[11px]">{t("ov.rec.share_total", { pct: fmt.num(share), total: fmt.money(total) })}</p>
      </div>
    </article>
  );
}
