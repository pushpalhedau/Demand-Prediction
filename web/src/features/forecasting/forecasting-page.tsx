"use client";

import { MarketPulse } from "@/features/sentiment/market-pulse";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Loader2, SlidersHorizontal } from "lucide-react";
import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Line, ReferenceDot, ReferenceLine, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { bridge, joinSeries, splitByYear } from "@/components/charts/series";
import { valueTip } from "@/components/charts/tooltip";
import { PanelSkeleton } from "@/components/data/chart-card";
import { RichText } from "@/components/data/rich-text";
import { Section } from "@/components/data/section";
import { Sparkline } from "@/components/data/sparkline";
import { EmptyState, ErrorState } from "@/components/data/states";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { ForecastClosing } from "./champion-panel";
import { ApiError, api } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { dayName, formatMonth, monthName } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { ForecastCheck, ForecastOptions, ForecastReport, Lever } from "@/lib/types";

type Target = "units_sold" | "total_revenue_incl_tax";
type Scenario = "low" | "expected" | "high";
const ALL_BRANDS = "__all__";

/** Level monthly payment on a loan at an APR: the same formula the what-if model uses. */
function monthlyPayment(apr: number, loan: number, months: number): number {
  const r = apr / 100 / 12;
  return r <= 0 ? loan / months : (loan * r) / (1 - (1 + r) ** -months);
}

export function ForecastingPage() {
  const { t } = usePresentation();
  const fmt = useFormat();
  const { data: me } = useMe();
  const { filters, apiParams } = useFilters();

  const [target, setTarget] = useState<Target>("units_sold");
  const [horizon, setHorizon] = useState<3 | 6 | 12>(3);
  const [scenario, setScenario] = useState<Scenario>("expected");
  const [brandPick, setBrandPick] = useState<string | null>(null);
  const [overrides, setOverrides] = useState<Record<string, number>>({});
  const [pending, setPending] = useState<Record<string, number>>({});
  const brand = brandPick ?? (filters.brand || "");

  const options = useDashboardQuery<ForecastOptions>("fc-options", "/api/forecasting/options");
  const report = useQuery<ForecastReport>({
    queryKey: ["fc-report", apiParams, target, horizon, brand, overrides],
    queryFn: () =>
      api<ForecastReport>("/api/forecasting/report", {
        method: "POST",
        params: apiParams,
        body: { target, horizon_months: horizon, brand: brand || null, overrides: Object.keys(overrides).length ? overrides : null },
      }),
    staleTime: 5 * 60_000,
  });

  const leverLabel = (l: Lever) =>
    ({
      crude_oil_price_usd: `${t("fc.lever.crude")} (USD/${t("fc.barrel")})`,
      petrol_price_per_litre: `${t("fc.lever.petrol")} (${me?.organisation.currency ?? ""}/${t("fc.litre")})`,
      diesel_price_per_litre: `${t("fc.lever.diesel")} (${me?.organisation.currency ?? ""}/${t("fc.litre")})`,
      auto_loan_apr_pct: `${t("fc.lever.apr")} (%)`,
    })[l.key] ?? l.key;

  const scope = [
    brand || null,
    filters.category ? `${filters.category} ${t("fc.segment")}` : null,
    filters.region ? `${filters.region} ${t("fc.stores")}` : null,
    filters.fuel ? `${filters.fuel} ${t("fc.only")}` : null,
  ].filter(Boolean);

  const ok = report.data?.status === "ok" ? report.data : null;
  const hasLevers = Boolean(options.data && options.data.levers.length > 0);

  return (
    <div className="space-y-5">
      <MarketPulse context="forecast" />
      <Collapsible defaultOpen={Object.keys(overrides).length > 0} className="bg-card rounded-2xl border p-3 shadow-xs">
        <div className="flex flex-wrap items-center gap-2">
          <PillSelect label={t("fc.forecast")} value={target} onValueChange={(v) => setTarget(v as Target)}>
            <SelectItem value="units_sold">{t("fc.units_sold")}</SelectItem>
            <SelectItem value="total_revenue_incl_tax">{t("sa.fc.revenue")}</SelectItem>
          </PillSelect>
          <PillSelect label={t("fc.looking_ahead")} value={String(horizon)} onValueChange={(v) => setHorizon(Number(v) as 3 | 6 | 12)}>
            {[3, 6, 12].map((m) => (
              <SelectItem key={m} value={String(m)}>{t("fc.months", { n: m })}</SelectItem>
            ))}
          </PillSelect>
          <PillSelect label={t("filter.brand")} value={brand || ALL_BRANDS} onValueChange={(v) => setBrandPick(v === ALL_BRANDS ? "" : v)}>
            <SelectItem value={ALL_BRANDS}>{t("fc.all_brands")}</SelectItem>
            {(options.data?.brands ?? []).map((b) => (
              <SelectItem key={b} value={b}>{b}</SelectItem>
            ))}
          </PillSelect>
          {hasLevers && (
            <CollapsibleTrigger asChild>
              <Button variant="outline" className="h-9 gap-2 rounded-full px-4 text-xs font-medium shadow-none">
                <SlidersHorizontal className="size-3.5" /> {t("fc.whatif.short")}
                {Object.keys(overrides).length > 0 && <span className="bg-primary size-1.5 rounded-full" aria-label={t("fc.whatif.active")} />}
              </Button>
            </CollapsibleTrigger>
          )}
          {scope.length > 0 && <p className="text-muted-foreground px-1 text-xs">{t("fc.scope")}: {scope.join(" · ")}</p>}
        </div>
        {hasLevers && options.data && (
          <CollapsibleContent className="space-y-5 border-t pt-4 mt-3">
            <p className="text-muted-foreground text-sm">{t("fc.whatif.title")}. {t("fc.whatif.caption")}</p>
            <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-4">
              {options.data.levers.map((l) => {
                const current = pending[l.key] ?? overrides[l.key] ?? l.current;
                const loan = options.data?.average_loan ?? 0;
                const pay = monthlyPayment(current, loan, 60);
                const base = monthlyPayment(l.current, loan, 60);
                return (
                  <div key={l.key} className="space-y-3">
                    <div className="flex items-baseline justify-between gap-2">
                      <Label className="text-sm">{leverLabel(l)}</Label>
                      <span className="tabular text-sm font-medium">{fmt.num(current, l.step < 1 ? 2 : 0)}</span>
                    </div>
                    <Slider min={l.min} max={l.max} step={l.step} value={[current]} onValueChange={([v]) => setPending((p) => ({ ...p, [l.key]: v ?? l.current }))} />
                    {l.key === "auto_loan_apr_pct" && loan > 0 && (
                      <p className="text-muted-foreground text-xs">
                        {t("fc.payment", { pay: fmt.money(pay), loan: fmt.money(loan), delta: `${pay >= base ? "+" : "−"}${fmt.money(Math.abs(pay - base))}` })}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() => {
                  const merged = { ...overrides, ...pending };
                  const changed = Object.fromEntries(Object.entries(merged).filter(([k, v]) => Math.abs(v - (options.data?.levers.find((l) => l.key === k)?.current ?? v)) > 1e-6));
                  setOverrides(changed);
                  setPending({});
                }}
              >
                {t("fc.apply")}
              </Button>
              <Button size="sm" variant="outline" onClick={() => { setOverrides({}); setPending({}); }}>
                {t("fc.reset")}
              </Button>
            </div>
          </CollapsibleContent>
        )}
      </Collapsible>

      {report.isPending ? (
        <div className="space-y-5" aria-busy>
          <Skeleton className="h-36 w-full rounded-2xl" />
          <PanelSkeleton height={440} />
          <p className="text-muted-foreground text-center text-sm">{t("fc.training")}</p>
        </div>
      ) : report.isError ? (
        <ErrorState message={report.error.message} reference={report.error instanceof ApiError ? report.error.reference : undefined} />
      ) : ok ? (
        <Result data={ok} target={target} horizon={horizon} scenario={scenario} onScenario={setScenario} brand={brand} />
      ) : (
        <EmptyState title={t(`fc.status.${report.data.status}`)}>{report.data.status === "no_data" ? t("fc.status.no_data_hint") : undefined}</EmptyState>
      )}
    </div>
  );
}

/** A rounded pill selector: muted label, bold value. */
function PillSelect({ label, value, onValueChange, children }: { label: string; value: string; onValueChange: (v: string) => void; children: ReactNode }) {
  return (
    <Select value={value} onValueChange={onValueChange}>
      <SelectTrigger size="sm" className="bg-muted hover:bg-muted/70 dark:bg-muted h-9 min-w-[7.5rem] gap-2 rounded-full border-0 px-4 shadow-none" aria-label={label}>
        <span className="text-muted-foreground text-xs font-normal">{label}</span>
        <span className="text-xs font-semibold"><SelectValue /></span>
      </SelectTrigger>
      <SelectContent>{children}</SelectContent>
    </Select>
  );
}

const fullMonth = (month: number, lang: string) => new Date(2000, month - 1, 1).toLocaleString(lang === "de" ? "de-DE" : "en-GB", { month: "long" });
const fullDay = (day: number, lang: string) => new Date(2024, 0, 1 + day).toLocaleString(lang === "de" ? "de-DE" : "en-GB", { weekday: "long" });

const SCENARIOS: Scenario[] = ["low", "expected", "high"];

function Result({ data: d, target, horizon, scenario, onScenario, brand }: { data: ForecastReport; target: Target; horizon: number; scenario: Scenario; onScenario: (s: Scenario) => void; brand: string }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const { apiParams } = useFilters();
  const [withNews, setWithNews] = useState(false);
  // The news-aware model is a second training run, so it only runs once the box is ticked.
  const news = useQuery<ForecastCheck>({
    queryKey: ["fc-sentiment", apiParams, target, horizon, brand],
    queryFn: () => api<ForecastCheck>("/api/sentiment/forecast-check", { method: "POST", params: { ...apiParams, ...(brand ? { brand } : {}) }, body: { target, horizon_days: horizon === 12 ? 365 : horizon * 30 } }),
    enabled: withNews,
    staleTime: 10 * 60_000,
  });
  const isUnits = target === "units_sold";
  const h = d.headline!;
  const word = isUnits ? t("cmp.word.units") : t("cmp.word.revenue");
  const value = (v: number) => (isUnits ? fmt.compact(v) : fmt.money(v));
  const exact = (v: number) => (isUnits ? fmt.num(v) : fmt.money(v, false));
  const scenarioName: Record<Scenario, string> = { low: t("fc.conservative"), expected: t("fc.expected"), high: t("fc.optimistic") };

  // The backend states the year-on-year and run-rate figures for the expected case; re-base them on the chosen scenario.
  const pick = h[scenario];
  const lastYear = h.yoy_pct === null ? null : h.expected / (1 + h.yoy_pct / 100);
  const yoy = lastYear ? (pick / lastYear - 1) * 100 : null;
  const trailing = h.run_rate_delta_pct === null ? null : h.run_rate / (1 + h.run_rate_delta_pct / 100);
  const runRate = pick / horizon;
  const runRateDelta = trailing ? (runRate / trailing - 1) * 100 : null;

  const newsSeries = useMemo(() => {
    if (!withNews || news.data?.status !== "ok" || !news.data.rows) return null;
    const pts = news.data.rows.filter((r) => r.news_aware != null).map((r) => ({ x: String(r.x).slice(0, 10), y: r.news_aware as number }));
    return pts.length ? pts : null;
  }, [withNews, news.data]);

  const chart = useMemo(() => {
    if (!d.history || !d.forecast) return null;
    const history = d.history.map((p) => ({ x: p.x, y: p.y }));
    const last = history[history.length - 1];
    const year = Number(last?.x.slice(0, 4));
    const { prev, curr } = splitByYear(history, year);
    const series = (key: Scenario) => d.forecast!.map((f) => ({ x: f.x, y: f[key] }));
    const upTo = newsSeries && last ? newsSeries.filter((p) => p.x <= last.x) : [];
    const ahead = newsSeries && last ? newsSeries.filter((p) => p.x > last.x) : [];
    const rows = joinSeries({
      prev,
      curr,
      prediction: bridge(history, series(scenario)),
      expected: series("expected"),
      low: series("low"),
      high: series("high"),
      sentiment: upTo,
      sentimentAhead: bridge(upTo, ahead),
    });
    return { rows, last, first: d.forecast[0], end: d.forecast[d.forecast.length - 1] };
  }, [d, scenario, newsSeries]);

  const config = {
    prev: { label: t("fc.earlier_years"), color: "var(--series-curr)" },
    curr: { label: t("fc.this_year"), color: "var(--series-curr)" },
    prediction: { label: scenarioName[scenario], color: "var(--series-fcst)" },
    sentiment: { label: t("fc.news.line"), color: "var(--chart-2)" },
    sentimentAhead: { label: t("fc.news.line_ahead"), color: "var(--chart-2)" },
  } satisfies ChartConfig;

  const period = useMemo(() => {
    if (!chart?.first || !chart.end) return "";
    const [fy, fm] = chart.first.x.split("-").map(Number);
    const [ey, em] = chart.end.x.split("-").map(Number);
    const a = monthName(fm!, lang);
    return fy === ey ? `${a} – ${monthName(em!, lang)} ${ey}` : `${a} ${fy} – ${monthName(em!, lang)} ${ey}`;
  }, [chart, lang]);

  return (
    <div className="space-y-5">
      {d.what_if?.active && (
        <p className="bg-accent text-accent-foreground rounded-md px-3 py-2 text-sm">
          <RichText text={t("fc.whatif.impact", { word, pct: fmt.pct(d.what_if.net_pct, 1, true), value: value(d.what_if.value_shift) })} />
        </p>
      )}

      <div className="grid gap-5 lg:grid-cols-[5fr_8fr]">
        <div className="flex flex-col justify-between gap-6 rounded-2xl bg-[oklch(0.78_0.12_240)] p-6 text-white shadow-xs">
          <div className="space-y-1">
            <p className="text-sm font-medium">{t("fc.kpi.scenario", { scenario: scenarioName[scenario], word, n: horizon })}</p>
            <p className="text-xs opacity-80">{t(d.headline_source === "champion" ? "fc.src.champion" : "fc.src.current")}</p>
          </div>
          <div className="flex items-end justify-between gap-3">
            <div className="space-y-3">
              <p className="font-heading tabular text-4xl leading-none font-semibold tracking-[-0.02em]">{value(pick)}</p>
              {yoy !== null && (
                <p className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="tabular inline-flex items-center gap-0.5 rounded-full border border-white/70 px-2 py-0.5 font-medium">
                    {yoy < 0 ? <ArrowDownRight className="size-3" aria-hidden /> : <ArrowUpRight className="size-3" aria-hidden />}
                    {fmt.pct(yoy, 0, true)}
                  </span>
                  <span>{t("fc.hero.vs_last_year", { v: lastYear === null ? "" : value(lastYear) })}</span>
                </p>
              )}
            </div>
            {d.history && <Sparkline values={d.history.slice(-12).map((p) => p.y)} width={96} height={34} color="white" label={t("fc.kpi.scenario", { scenario: scenarioName[scenario], word, n: horizon })} />}
          </div>
        </div>

        <div className="bg-card divide-y rounded-2xl border px-6 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-4">
            <div className="min-w-0">
              <p className="text-sm font-medium">{t("fc.scenario")}</p>
            </div>
            <ToggleGroup type="single" variant="outline" size="sm" value={scenario} onValueChange={(v) => v && onScenario(v as Scenario)} aria-label={t("fc.scenario")}>
              {SCENARIOS.map((s) => (
                <ToggleGroupItem key={s} value={s}>{scenarioName[s]}</ToggleGroupItem>
              ))}
            </ToggleGroup>
          </div>
          <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-4 sm:grid-cols-[minmax(0,13rem)_minmax(0,1fr)_7rem]">
            <p className="text-sm font-medium">{t("fc.kpi.runrate")}</p>
            <div className="hidden sm:block">
              {runRateDelta !== null && (
                <span className={cn("tabular inline-flex items-center gap-0.5 text-xs font-medium", runRateDelta >= 0 ? "text-success" : "text-destructive")}>
                  {runRateDelta >= 0 ? <ArrowUpRight className="size-3" aria-hidden /> : <ArrowDownRight className="size-3" aria-hidden />}
                  {t("fc.vs_trailing", { pct: fmt.pct(runRateDelta, 0, true) })}
                </span>
              )}
            </div>
            <p className="font-heading tabular text-right text-xl font-semibold">{value(runRate)}</p>
          </div>
        </div>
      </div>

      {chart && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_13rem]">
          <ChartFrame
            card
            headline={t("fc.chart.head", { n: horizon, scenario: scenarioName[scenario] })}
            description={
              <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <span className="flex items-center gap-1.5"><span className="bg-series-curr h-0.5 w-4 rounded-full" />{t("fc.earlier_years")}</span>
                <span className="flex items-center gap-1.5"><span className="bg-series-curr h-0.5 w-4 rounded-full" />{t("fc.this_year")}</span>
                <span className="flex items-center gap-1.5"><span className="w-4 border-t-2 border-dotted" style={{ borderColor: "var(--series-fcst)" }} />{scenarioName[scenario]}</span>
                {newsSeries && <span className="flex items-center gap-1.5"><span className="bg-chart-2 h-0.5 w-4 rounded-full" />{t("fc.news.line")}</span>}
              </span>
            }
            csv={{
              filename: "demand_forecast.csv",
              headers: [t("ov.export.month"), t("fc.booked"), t("fc.conservative"), t("fc.expected"), t("fc.optimistic"), t("fc.news.line")],
              rows: chart.rows.map((r) => [r.x, r.curr ?? r.prev, r.low, r.expected, r.high, r.sentiment ?? r.sentimentAhead]),
            }}
          >
            {(height) => (
              <>
                <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
                  <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
                    <Checkbox checked={withNews} onCheckedChange={(v) => setWithNews(v === true)} aria-label={t("fc.news.include")} />
                    {t("fc.news.include")}
                  </label>
                  {withNews && news.isFetching && <span className="text-muted-foreground text-xs">{t("fc.news.training")}</span>}
                  {withNews && news.isError && <span className="text-destructive text-xs">{t("fc.news.failed")}</span>}
                  {withNews && !news.isFetching && !news.isError && news.data && !newsSeries && <span className="text-muted-foreground text-xs">{t("fc.news.none")}</span>}
                </div>
                <div className="relative">
                {withNews && news.isFetching && (
                  <div role="status" aria-live="polite" className="bg-card/70 absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 rounded-lg backdrop-blur-[1px]">
                    <Loader2 className="text-primary size-7 animate-spin" aria-hidden />
                    <span className="text-sm font-medium">{t("fc.news.training")}</span>
                  </div>
                )}
                <ChartContainer config={config} className="w-full" style={{ height: height + 40 }}>
                  <ComposedChart data={chart.rows} margin={{ left: 0, right: 12, top: 20 }}>
                    <CartesianGrid vertical={false} strokeOpacity={0.6} />
                    <XAxis dataKey="x" tickFormatter={(v: string) => formatMonth(v, lang)} tickLine={false} axisLine={false} tickMargin={10} minTickGap={24} />
                    <YAxis tickFormatter={(v: number) => value(v)} tickLine={false} axisLine={false} width={isUnits ? 52 : 88} domain={["auto", "auto"]} />
                    <ChartTooltip
                      cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }}
                      content={<ChartTooltipContent labelFormatter={(_, p) => formatMonth(String(p?.[0]?.payload?.x ?? ""), lang)} formatter={valueTip(config, (v) => exact(v))} />}
                    />
                    {chart.last && (
                      <ReferenceLine
                        x={chart.last.x}
                        stroke="var(--muted-foreground)"
                        strokeDasharray="3 3"
                        strokeOpacity={0.6}
                        label={{ value: t("fc.last_booked"), position: "top", fill: "var(--muted-foreground)", fontSize: 9, letterSpacing: "0.08em" }}
                      />
                    )}
                    <Line dataKey="prev" stroke="var(--color-prev)" strokeWidth={2} dot={{ r: 2.5 }} connectNulls />
                    <Line dataKey="curr" stroke="var(--color-curr)" strokeWidth={2} dot={{ r: 2.5 }} connectNulls />
                    <Line dataKey="prediction" stroke="var(--series-fcst)" strokeWidth={2} strokeDasharray="2 5" strokeLinecap="round" dot={{ r: 2.5, fill: "var(--series-fcst)", strokeWidth: 0 }} connectNulls isAnimationActive={false} />
                    {newsSeries && <Line dataKey="sentiment" stroke="var(--chart-2)" strokeWidth={2} dot={false} connectNulls />}
                    {newsSeries && <Line dataKey="sentimentAhead" stroke="var(--chart-2)" strokeWidth={2} strokeDasharray="2 5" strokeLinecap="round" dot={false} connectNulls isAnimationActive={false} />}
                    {chart.last && <ReferenceDot x={chart.last.x} y={chart.last.y} r={4} fill="var(--card)" stroke="var(--series-curr)" strokeWidth={1.5} ifOverflow="visible" />}
                  </ComposedChart>
                </ChartContainer>
                </div>
                <p className="text-muted-foreground mt-1 text-[11px]">{isUnits ? t("fc.chart.units_per_month") : t("fc.chart.revenue_per_month")}</p>
              </>
            )}
          </ChartFrame>

          <aside className="bg-card flex flex-col gap-4 rounded-2xl border p-5 shadow-xs">
            <div>
              <p className="text-sm font-semibold">{t("fc.window_total", { period })}</p>
            </div>
            <ScenarioGauge low={h.low} expected={h.expected} high={h.high} selected={scenario} onSelect={onScenario} value={value} labels={scenarioName} />
          </aside>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[11fr_9fr]">
        {d.seasonality?.monthly ? (
          <Season
            title={t("fc.season.month")}
            rows={d.seasonality.monthly.map((m) => ({ key: m.month, label: monthName(m.month, lang), full: fullMonth(m.month, lang), effect: m.effect }))}
            note={t("fc.season.month_note")}
          />
        ) : (
          <EmptyState title={t("fc.season.none")} />
        )}
        {d.seasonality?.weekly ? (
          <Season
            title={t("fc.season.week")}
            rows={d.seasonality.weekly.map((w) => ({ key: w.day, label: dayName(w.day, lang), full: fullDay(w.day, lang), effect: w.effect }))}
            note={t("fc.season.week_note")}
          />
        ) : (
          <EmptyState title={t("fc.season.none")} />
        )}
      </div>

      <ForecastClosing />
    </div>
  );
}

/** A vertical gauge of the three scenarios. Each label selects its scenario; the tick marks the one in use. */
function ScenarioGauge({
  low,
  expected,
  high,
  selected,
  onSelect,
  value,
  labels,
}: {
  low: number;
  expected: number;
  high: number;
  selected: Scenario;
  onSelect: (s: Scenario) => void;
  value: (v: number) => string;
  labels: Record<Scenario, string>;
}) {
  const values: Record<Scenario, number> = { low, expected, high };
  const ratioOf = (v: number) => (high > low ? Math.min(1, Math.max(0, (v - low) / (high - low))) : 0.5);
  const button = (s: Scenario, position: string, style?: CSSProperties) => (
    <button
      type="button"
      aria-pressed={selected === s}
      onClick={() => onSelect(s)}
      className={cn("absolute rounded-md px-2 py-1 text-left transition-colors", position, selected === s ? "bg-accent" : "hover:bg-muted")}
      style={style}
    >
      <span className="text-muted-foreground block text-[10px] font-medium tracking-[0.08em] uppercase">{labels[s]}</span>
      <span className={cn("font-heading tabular block leading-tight font-semibold", s === "expected" ? "text-xl" : "text-base")}>{value(values[s])}</span>
    </button>
  );
  return (
    <div className="relative flex min-h-56 flex-1 gap-4">
      <div className="relative w-2.5 shrink-0 rounded-full" style={{ background: "linear-gradient(0deg, var(--brand-from), var(--brand-to))" }}>
        <span className="bg-foreground absolute -inset-x-1 h-0.5 rounded-full transition-[bottom]" style={{ bottom: `calc(${ratioOf(values[selected]) * 100}% - 1px)` }} />
      </div>
      <div className="relative flex-1">
        {button("high", "top-0 -left-2")}
        {button("expected", "-left-2", { bottom: `${Math.min(75, Math.max(25, ratioOf(expected) * 100))}%`, transform: "translateY(50%)" })}
        {button("low", "bottom-0 -left-2")}
      </div>
    </div>
  );
}

interface SeasonRow {
  key: number;
  label: string;
  full: string;
  effect: number;
}

/** Seasonal effect per month or weekday as a bar chart around the average, with the busiest and quietest bars at full strength. */
function Season({ title, rows, note }: { title: string; rows: SeasonRow[]; note: string }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const ranked = [...rows].sort((a, b) => b.effect - a.effect);
  const busiest = ranked[0]!;
  const quietest = ranked[ranked.length - 1]!;
  const config = { effect: { label: t("fc.effect"), color: "var(--brand-to)" } } satisfies ChartConfig;
  const signed = (v: number) => `${v < 0 ? "−" : "+"}${fmt.num(Math.abs(v), 1)}`;

  return (
    <Section card title={title}>
      <ChartContainer config={config} className="h-60 w-full">
        <BarChart data={rows} margin={{ left: 0, right: 8, top: 12 }}>
          <CartesianGrid vertical={false} strokeOpacity={0.6} />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} interval={0} tick={{ fontSize: 11 }} />
          <YAxis tickFormatter={(v: number) => signed(v)} tickLine={false} axisLine={false} width={44} />
          <ReferenceLine y={0} stroke="var(--muted-foreground)" />
          <ChartTooltip
            cursor={{ fill: "var(--muted)", opacity: 0.5 }}
            content={
              <ChartTooltipContent
                labelFormatter={(_, p) => String((p?.[0]?.payload as SeasonRow | undefined)?.full ?? "")}
                formatter={valueTip(config, (v) => signed(v))}
              />
            }
          />
          <Bar dataKey="effect" radius={3} maxBarSize={28}>
            {rows.map((r) => {
              const extreme = r.key === busiest.key || r.key === quietest.key;
              return <Cell key={r.key} fill={r.effect < 0 ? "var(--destructive)" : "var(--brand-to)"} fillOpacity={extreme ? 1 : 0.55} />;
            })}
          </Bar>
        </BarChart>
      </ChartContainer>
      <p className="text-muted-foreground mt-2 text-[11px]">{note}</p>
    </Section>
  );
}
