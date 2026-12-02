"use client";

import { ArrowRight } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { FORECAST_STROKE, ForecastGradient } from "@/components/charts/forecast-marks";
import { bridge, joinSeries } from "@/components/charts/series";
import { valueTip } from "@/components/charts/tooltip";
import { PanelSkeleton } from "@/components/data/chart-card";
import { Section } from "@/components/data/section";
import { EmptyState, ErrorState } from "@/components/data/states";
import { Skeleton } from "@/components/ui/skeleton";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { ApiError } from "@/lib/api";
import { formatMonth } from "@/lib/format";
import { useFormat, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import Link from "next/link";
import type { Recommendations as RecommendationsData } from "@/lib/types";

/** Where each kind of play is worked on: the tab that holds the detail behind it. */
export const PLAY_TAB: Record<string, { href: string; key: string }> = {
  Inventory: { href: "/inventory", key: "tab.inventory" },
  Allocation: { href: "/inventory", key: "tab.inventory" },
  Demand: { href: "/forecasting", key: "tab.forecasting" },
  Target: { href: "/regional", key: "tab.regional" },
  Velocity: { href: "/regional", key: "tab.regional" },
  Margin: { href: "/regional", key: "tab.regional" },
};
import { useRecommendations } from "./queries";

const GRADIENT = "linear-gradient(90deg, var(--brand-from), var(--brand-to))";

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

      <TargetSummary data={data} />

      <Section card title={t("ov.rec.next.title")}>
        {plays.length ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm leading-relaxed">{t("ov.rec.plan_pointer", { n: plays.length })}</p>
            <Link href="/plan" className="hover:bg-accent inline-flex items-center gap-1.5 rounded-full border px-4 py-1.5 text-sm font-medium transition-colors">
              {t("ov.rec.open", { tab: t("tab.plan") })}
              <ArrowRight className="size-3.5" aria-hidden />
            </Link>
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

/**
 * "Are we on track for the yearly target?" answered in one sentence, with the three numbers behind it (sold, expected, target) and
 * what closing the gap takes. Everything here is measured except the profit, which is an estimate and says so.
 */
function TargetSummary({ data }: { data: RecommendationsData }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const { landing } = data;
  const target = landing.annual_target ?? 0;
  const sold = landing.ttm_units ?? 0;
  const expected = landing.projected_12m_units ?? 0;
  const gap = landing.unit_gap ?? 0; // target minus expected: above zero means short of the target
  const stores = landing.n_stores ?? 0;
  const word = (n: number) => t(Math.round(n) === 1 ? "ov.pt.car" : "ov.pt.cars");
  const period = (points: { x: string }[] | undefined, from: number, to?: number) => {
    const part = (points ?? []).slice(from, to);
    return part.length ? `${formatMonth(part[0]!.x.slice(0, 7), lang)} – ${formatMonth(part[part.length - 1]!.x.slice(0, 7), lang)}` : "";
  };

  if (!target) {
    return (
      <section className="bg-card space-y-2 rounded-2xl border p-6 shadow-xs">
        <h2 className="text-muted-foreground text-xs font-semibold tracking-[0.08em] uppercase">{t("ov.pt.question")}</h2>
        <p className="font-heading text-lg font-semibold">{t("ov.rec.noplan")}</p>
      </section>
    );
  }

  const soldPct = (sold / target) * 100;
  const expectedPct = (expected / target) * 100;
  const state: "short" | "on" | "ahead" = Math.abs(gap) <= target * 0.005 ? "on" : gap > 0 ? "short" : "ahead";
  const tone = state === "short" ? "text-destructive" : "text-success";
  const answer = t(`ov.pt.answer_${state}`, {
    expected: fmt.num(expected),
    cars_word: word(expected),
    gap: `${fmt.num(Math.abs(gap))} ${word(Math.abs(gap))}`,
    target: fmt.num(target),
  });

  const perStore = landing.gap_per_store_month ?? 0;
  const shown = perStore < 10 ? Math.round(perStore * 10) / 10 : Math.round(perStore);
  const money = fmt.money(Math.abs(gap) * data.gross_per_unit);
  const max = Math.max(125, Math.ceil(Math.max(soldPct, expectedPct) / 5) * 5 + 5);
  const at = (v: number) => `${Math.min(100, (v / max) * 100)}%`;

  return (
    <section className="bg-card space-y-5 rounded-2xl border p-6 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-muted-foreground text-xs font-semibold tracking-[0.08em] uppercase">{t("ov.pt.question")}</h2>
        <span className={cn("rounded-full border px-2.5 py-0.5 text-xs font-medium", tone)}>{t(`ov.pt.status_${state}`)}</span>
      </div>

      <p className="font-heading max-w-4xl text-xl leading-snug font-semibold tracking-[-0.01em]">{answer}</p>

      <div role="img" aria-label={`${t("ov.pt.sold")}: ${fmt.num(soldPct)}%; ${t("ov.pt.expected")}: ${fmt.num(expectedPct)}%; ${t("ov.pt.target")}: 100%`}>
        <div className="bg-muted relative h-2.5 rounded-full">
          <div className="absolute inset-y-0 left-0 rounded-full opacity-35" style={{ width: at(expectedPct), background: GRADIENT }} />
          <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: at(soldPct), background: GRADIENT }} />
          <div className="bg-foreground absolute -inset-y-1 w-0.5 rounded-full" style={{ left: at(100) }} />
        </div>
      </div>

      <dl className="grid gap-5 sm:grid-cols-3">
        <Figure marker={<span className="size-2.5 rounded-full" style={{ background: GRADIENT }} />} label={t("ov.pt.sold")}
          detail={period(landing.history, -12)} value={fmt.num(sold)} note={t("ov.pt.pct_of_target", { pct: fmt.num(soldPct) })} />
        <Figure marker={<span className="size-2.5 rounded-full opacity-35" style={{ background: GRADIENT }} />} label={t("ov.pt.expected")}
          detail={period(landing.projection, 0)} value={fmt.num(expected)} note={t("ov.pt.pct_of_target", { pct: fmt.num(expectedPct) })} />
        <Figure marker={<span className="bg-foreground h-3 w-0.5 rounded-full" />} label={t("ov.pt.target")} detail={t("ov.pt.target_sub")}
          value={fmt.num(target)} />
      </dl>

      <div className="space-y-1 border-t pt-4 text-sm leading-relaxed">
        {state === "short" ? (
          <>
            <p className="font-medium">
              {perStore < 0.5
                ? t("ov.pt.close_less", { stores })
                : t("ov.pt.close_more", { stores, n: fmt.num(shown, shown % 1 ? 1 : 0), cars_word: t(shown === 1 ? "ov.pt.car" : "ov.pt.cars") })}
            </p>
            <p className="text-muted-foreground">{t("ov.pt.money_short", { money })}</p>
          </>
        ) : (
          <>
            <p className="font-medium">{t("ov.rec.no_extra")}</p>
            {state === "ahead" && <p className="text-muted-foreground">{t("ov.pt.money_ahead", { money })}</p>}
          </>
        )}
      </div>
    </section>
  );
}

function Figure({ marker, label, detail, value, note }: { marker: ReactNode; label: string; detail?: string; value: string; note?: string }) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="flex items-center gap-2 text-sm font-medium">
        {marker}
        {label}
      </dt>
      {detail && <p className="text-muted-foreground text-xs">{detail}</p>}
      <dd className="font-heading tabular text-2xl leading-tight font-semibold">{value}</dd>
      {note && <p className="text-muted-foreground text-xs">{note}</p>}
    </div>
  );
}
