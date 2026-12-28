"use client";

import { MarketPulse } from "@/features/sentiment/market-pulse";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, TriangleAlert } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { PageHeading } from "@/components/data/page-heading";
import { Sparkline } from "@/components/data/sparkline";
import { EmptyState } from "@/components/data/states";
import { Skeleton } from "@/components/ui/skeleton";
import { PLAY_TAB } from "@/features/overview/recommendations";
import { useRecommendations } from "@/features/overview/queries";
import { api } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { formatDate, formatMonth } from "@/lib/format";
import { NAV } from "@/lib/nav";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import type { AgedLine, ForecastReport, PricePlan, Play, RevenueStory, Scorecard, StockPlan } from "@/lib/types";

type T = (key: string, vars?: Record<string, string | number>) => string;
type Direction = "out" | "missing" | "unlock";

/** "unit"/"units", "line"/"lines": the one place plural nouns are chosen, so no sentence says "1 units". */
function useWord() {
  const { t } = usePresentation();
  return (n: number, base: "unit" | "line") => t(`plan.word.${base}${n === 1 ? "" : "s"}`);
}

/** Which way the money moves decides the colour: red going out, amber not coming in, green to be earned. */
const DIRECTION_STYLE: Record<Direction, { text: string; color: string }> = {
  out: { text: "text-destructive", color: "var(--destructive)" },
  missing: { text: "text-warning", color: "var(--warning)" },
  unlock: { text: "text-success", color: "var(--success)" },
};
const DIRECTIONS: Direction[] = ["out", "missing", "unlock"];

/**
 * The monthly plan: one guided page that walks from "what will sell" to "what to do about stock" to "why it matters", with the
 * other dashboards as the detail behind it. It reuses the same queries as those dashboards, so nothing is computed twice. It
 * says plainly when its data is old.
 */
/** The next-quarter forecast for whatever the filters select (the group, or one store on its own page). */
export function usePlanForecast() {
  const { apiParams } = useFilters();
  return useQuery<ForecastReport>({
    queryKey: ["fc-report", apiParams, "units_sold", 3, "", {}],
    queryFn: () => api<ForecastReport>("/api/forecasting/report", { method: "POST", params: apiParams, body: { target: "units_sold", horizon_months: 3, brand: null, overrides: null } }),
    staleTime: 5 * 60_000,
  });
}

/** A link into another module that stays on the same store when the page is scoped to one. */
function useScopedHref() {
  const { filters } = useFilters();
  return (path: string) => (filters.store ? `${path}?store=${encodeURIComponent(filters.store)}` : path);
}

export function PlanPage() {
  const { t, lang } = usePresentation();
  const forecast = usePlanForecast();
  const stock = useDashboardQuery<StockPlan>("inv-plan", "/api/inventory/stock-plan");
  // Market pricing is offered to US-dollar accounts only: for anyone else the endpoint refuses and the step is simply left out.
  const price = useDashboardQuery<PricePlan>("pricing-plan", "/api/pricing/plan");
  const showPrice = !price.isError;

  const rows = forecast.data?.forecast ?? [];
  const period = rows.length ? `${formatMonth(rows[0]!.x.slice(0, 7), lang)} – ${formatMonth(rows[rows.length - 1]!.x.slice(0, 7), lang)}` : null;
  const fresh = forecast.data?.freshness;
  const stale = !!fresh?.stale && !!fresh.as_of;

  const headline = stale ? t("plan.headline_stale", { date: formatDate(fresh!.as_of!, lang) }) : period ? t("plan.headline", { period }) : t("plan.headline_none");

  return (
    <div className="space-y-8">
      <PageHeading eyebrow={t("plan.eyebrow")} headline={headline} />
      <MarketPulse context="plan" />
      {stale && <StaleBanner fresh={fresh!} />}
      <Rail showPrice={showPrice} />

      <div>
        <Step n={1} id="forecast" title={t("plan.step1.title")}>
          <ForecastStep query={forecast} />
        </Step>
        <Step n={2} id="act" title={t("plan.step2.title")}>
          <ActStep query={stock} />
        </Step>
        {showPrice && (
          <Step n={3} id="price" title={t("plan.price.title")}>
            <PriceStep query={price} />
          </Step>
        )}
        <Step n={showPrice ? 4 : 3} id="why" title={t("plan.step3.title")} last>
          <WhyStep />
        </Step>
      </div>
    </div>
  );
}

/* ── scaffolding ─────────────────────────────────────────────────────────────────────────────────────────────── */

export function StaleBanner({ fresh }: { fresh: NonNullable<ForecastReport["freshness"]> }) {
  const { t, lang } = usePresentation();
  const date = formatDate(fresh.as_of!, lang);
  const past = (fresh.past_months ?? []).map((m) => formatMonth(m.slice(0, 7), lang));
  return (
    <div role="status" className="flex gap-3 rounded-xl border px-4 py-3 text-sm" style={{ borderColor: "color-mix(in oklch, var(--warning) 45%, transparent)", background: "color-mix(in oklch, var(--warning) 10%, transparent)" }}>
      <TriangleAlert className="text-warning mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="space-y-0.5">
        <p className="font-medium">{t("plan.stale.title", { days: fresh.age_days ?? 0 })}</p>
        <p className="text-muted-foreground leading-relaxed">
          {past.length ? t("plan.stale.body", { date, past: new Intl.ListFormat(lang === "de" ? "de" : "en", { style: "long", type: "conjunction" }).format(past) }) : t("plan.stale.body_nopast", { date })}
        </p>
      </div>
    </div>
  );
}

export function Rail({ showPrice = false }: { showPrice?: boolean }) {
  const { t } = usePresentation();
  const items = [
    ["forecast", t("plan.rail.forecast")],
    ["act", t("plan.rail.act")],
    ...(showPrice ? ([["price", t("plan.rail.price")]] as const) : []),
    ["why", t("plan.rail.why")],
  ] as const;
  return (
    <nav aria-label={t("plan.eyebrow")} className="flex flex-wrap gap-2">
      {items.map(([id, label], i) => (
        <a key={id} href={`#${id}`} className="bg-card hover:bg-accent flex items-center gap-2 rounded-full border py-1 pr-4 pl-1 text-sm font-medium shadow-xs transition-colors">
          <span className="brand-gradient flex size-6 items-center justify-center rounded-full text-xs font-semibold text-white" aria-hidden>{i + 1}</span>
          {label}
        </a>
      ))}
    </nav>
  );
}

export function Step({ n, id, title, sub, last, children }: { n: number; id: string; title: string; sub?: string; last?: boolean; children: ReactNode }) {
  const { t } = usePresentation();
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="grid scroll-mt-20 grid-cols-[2.25rem_minmax(0,1fr)] gap-x-4 sm:grid-cols-[2.5rem_minmax(0,1fr)] sm:gap-x-5">
      <div className="flex flex-col items-center">
        <span className="brand-gradient flex size-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold text-white shadow-xs" aria-hidden>{n}</span>
        {!last && <span aria-hidden className="bg-border mt-2 w-px flex-1" />}
      </div>
      <div className="min-w-0 space-y-4 pb-10">
        <div className="space-y-1">
          <p className="text-muted-foreground text-[11px] font-semibold tracking-[0.1em] uppercase">{t("plan.step", { n })}</p>
          <h2 id={`${id}-h`} className="font-heading text-xl leading-tight font-semibold tracking-[-0.01em]">{title}</h2>
          {sub && <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">{sub}</p>}
        </div>
        {children}
      </div>
    </section>
  );
}

export function Cta({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="hover:bg-accent inline-flex items-center gap-1.5 rounded-full border px-4 py-1.5 text-sm font-medium transition-colors">
      {children}
      <ArrowRight className="size-3.5" aria-hidden />
    </Link>
  );
}

function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`bg-card rounded-2xl border p-5 shadow-xs ${className}`}>{children}</div>;
}

/* ── step 1: what will sell ──────────────────────────────────────────────────────────────────────────────────── */

export function ForecastStep({ query }: { query: ReturnType<typeof useQuery<ForecastReport>> }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const scoped = useScopedHref();
  const d = query.data;
  if (query.isPending) return <PanelSkeleton height={190} />;
  if (query.isError || !d || d.status !== "ok" || !d.headline) return <EmptyState title={t("plan.empty")} />;

  const h = d.headline;
  const past = d.freshness?.past_months ?? [];

  return (
    <div className="space-y-4">
      <div className="grid gap-5 lg:grid-cols-[5fr_8fr]">
        <div className="flex flex-col justify-between gap-5 rounded-2xl bg-[oklch(0.78_0.12_240)] p-6 text-white shadow-xs">
          <div className="space-y-1">
            <p className="text-sm font-medium">{t("plan.step1.card_label", { n: d.horizon_months ?? 3 })}</p>
            <p className="font-heading tabular text-5xl leading-none font-semibold tracking-[-0.02em]">{fmt.compact(h.expected)}</p>
          </div>
          {d.history && <Sparkline values={d.history.slice(-12).map((p) => p.y)} width={120} height={32} color="white" label={t("plan.step1.title")} />}
        </div>
        <Card className="flex items-center">
          <div className="grid w-full grid-cols-3 gap-3">
            {(d.forecast ?? []).map((f) => {
              const over = past.some((m) => f.x.startsWith(m));
              return (
                <div key={f.x} className={`min-w-0 space-y-0.5 ${over ? "opacity-60" : ""}`}>
                  <p className="text-muted-foreground text-xs">{formatMonth(f.x.slice(0, 7), lang)}</p>
                  <p className="font-heading tabular text-2xl font-semibold">{fmt.compact(f.expected)}</p>
                  <p className="text-muted-foreground tabular text-[11px]">{fmt.compact(f.low)} – {fmt.compact(f.high)}</p>
                  {over && <p className="text-warning text-[11px] font-medium">{t("plan.month.past")}</p>}
                </div>
              );
            })}
          </div>
        </Card>
      </div>
      <Cta href={scoped("/forecasting")}>{t("plan.step1.cta")}</Cta>
    </div>
  );
}

/* ── step 2: what to do about stock ──────────────────────────────────────────────────────────────────────────── */

function agedAction(t: T, a: AgedLine): string {
  const key = { wholesale: "inv.act.wholesale", dealer_trade: "inv.act.trade", hold: "inv.act.hold", markdown: "inv.act.markdown" }[a.action.kind];
  return t(key, { store: a.action.store ?? "" });
}

function ActStep({ query }: { query: ReturnType<typeof useDashboardQuery<StockPlan>> }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const scoped = useScopedHref();
  const word = useWord();
  const p = query.data;
  if (query.isPending) return <PanelSkeleton height={190} />;
  if (query.isError || !p || p.status === "no_inventory") return <EmptyState title={t("plan.step2.noinv")} />;
  if (p.status === "no_demand_data" || !p.summary) return <EmptyState title={t("plan.step2.src_none")} />;

  const s = p.summary;
  const orders = (p.order ?? []).slice(0, 5);
  const reduces = (p.reduce ?? []).slice(0, 3);
  const covered = p.pipeline_covered;
  const aged = p.aged && p.aged.units > 0 ? p.aged : null;
  const staleStock = p.freshness?.stale && p.freshness.as_of;
  const unitsText = (n: number) => t("plan.step2.units", { n: fmt.num(n), units_word: word(n, "unit") });

  return (
    <div className="space-y-4">
      {staleStock && (
        <p className="text-warning text-sm" role="status">
          {t("plan.step2.stale", { date: formatDate(p.freshness!.as_of, lang), days: p.freshness!.age_days })}
        </p>
      )}
      {p.demand_source === "recent_sales" && <p className="text-muted-foreground text-sm">{t("plan.step2.src_recent")}</p>}

      <div className="grid gap-5 md:grid-cols-2">
        <Card className="space-y-3">
          <div>
            <p className="font-heading tabular text-2xl font-semibold">{t("plan.step2.order", { units: fmt.num(s.order_units), units_word: word(s.order_units, "unit") })}</p>
            <p className="text-muted-foreground text-sm">{t("plan.step2.order_sub", { lines: s.order_lines, lines_word: word(s.order_lines, "line"), capital: fmt.money(s.order_capital), gross: fmt.money(s.gross_at_risk) })}</p>
          </div>
          {orders.length > 0 && (
            <div>
              <p className="text-muted-foreground mb-1 text-[11px] font-semibold tracking-[0.08em] uppercase">{t("plan.step2.top_orders")}</p>
              <ul className="divide-y text-sm">
                {orders.map((o, i) => (
                  <li key={`${i}${o.vehicle}`} className="flex items-center justify-between gap-3 py-1.5">
                    <span className="min-w-0 truncate font-medium">{o.vehicle}</span>
                    <span className="tabular text-muted-foreground shrink-0 text-xs">
                      {unitsText(o.qty)}
                      {(o.gross_at_risk ?? 0) > 0 && ` · ${t("plan.step2.at_risk", { amount: fmt.money(o.gross_at_risk ?? 0) })}`}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {covered && covered.lines > 0 && (
            <p className="text-muted-foreground border-t pt-3 text-xs leading-relaxed">
              {t("plan.step2.covered", { lines: covered.lines, lines_word: word(covered.lines, "line"), units: fmt.num(covered.inbound_units), units_word: word(covered.inbound_units, "unit") })}
            </p>
          )}
        </Card>

        <Card className="space-y-3">
          <div>
            <p className="font-heading tabular text-2xl font-semibold">{t("plan.step2.reduce", { units: fmt.num(s.reduce_units), units_word: word(s.reduce_units, "unit") })}</p>
            <p className="text-muted-foreground text-sm">{t("plan.step2.reduce_sub", { lines: s.reduce_lines, lines_word: word(s.reduce_lines, "line"), capital: fmt.money(s.capital_tied), carry: fmt.money(s.carry_per_month) })}</p>
          </div>
          {reduces.length > 0 && (
            <div>
              <p className="text-muted-foreground mb-1 text-[11px] font-semibold tracking-[0.08em] uppercase">{t("plan.step2.top_reduce")}</p>
              <ul className="divide-y text-sm">
                {reduces.map((r, i) => (
                  <li key={`${i}${r.vehicle}`} className="flex items-center justify-between gap-3 py-1.5">
                    <span className="min-w-0 truncate font-medium">{r.vehicle}</span>
                    <span className="tabular text-muted-foreground shrink-0 text-xs">
                      {unitsText(r.qty)} · {t("plan.step2.carry", { amount: fmt.money(r.carry_per_month ?? 0) })}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {aged && (
            <div className="space-y-2 border-t pt-3">
              <div>
                <p className="text-muted-foreground text-[11px] font-semibold tracking-[0.08em] uppercase">{t("plan.step2.aged_title", { days: aged.days })}</p>
                <p className="text-muted-foreground text-xs leading-relaxed">
                  {t("plan.step2.aged_sub", { units: fmt.num(aged.units), units_word: word(aged.units, "unit"), days: aged.days, capital: fmt.money(aged.capital), burn: fmt.money(aged.burn_per_month) })}
                </p>
              </div>
              <ul className="divide-y text-sm">
                {aged.lines.slice(0, 3).map((a, i) => (
                  <li key={`${i}${a.vehicle}${a.dealer}`} className="space-y-0.5 py-1.5">
                    <p className="flex items-center justify-between gap-3">
                      <span className="min-w-0 truncate font-medium">{a.vehicle}</span>
                      <span className="tabular text-muted-foreground shrink-0 text-xs">{t("plan.step2.aged_row", { units: fmt.num(a.units), units_word: word(a.units, "unit"), days: fmt.num(a.days_on_lot) })}</span>
                    </p>
                    <p className="text-muted-foreground text-xs">{a.dealer} · {agedAction(t, a)}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>
      <Cta href={scoped("/inventory")}>{t("plan.step2.cta")}</Cta>
    </div>
  );
}

/* ── step 3: why it matters ──────────────────────────────────────────────────────────────────────────────────── */

/* ── step 3: price ───────────────────────────────────────────────────────────────────────────────────────────── */

/**
 * The stock plan says what to order and clear; this says what to charge. It is read from the stored local market prices (never a paid
 * call), and every move is sized from the model's own sales and stock. The full table, sources and refresh live on the Price tab.
 */
function PriceStep({ query }: { query: ReturnType<typeof useDashboardQuery<PricePlan>> }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const p = query.data;
  if (query.isPending) return <PanelSkeleton height={190} />;
  if (!p || p.status !== "ok") {
    return (
      <Card className="space-y-3">
        <p className="text-muted-foreground text-sm leading-relaxed">{t("plan.price.no_market")}</p>
        <Cta href="/pricing">{t("plan.price.open")}</Cta>
      </Card>
    );
  }
  const moves = p.moves ?? [];
  const stale = (p.age_days ?? 0) > 14;
  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="space-y-1">
          <p className="font-heading text-2xl font-semibold">{moves.length ? t("plan.price.headline", { n: (p.lower ?? 0) + (p.raise ?? 0) }) : t("plan.price.headline_none")}</p>
          <p className="text-muted-foreground text-sm">{t("plan.price.sub", { compared: p.compared ?? 0, models: p.models ?? 0, lower: p.lower ?? 0, raise: p.raise ?? 0, hold: p.hold ?? 0 })}</p>
        </div>
        {moves.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-muted-foreground text-left text-[11px] font-semibold tracking-[0.08em] uppercase">
                  <th className="py-1.5 pr-3 font-semibold">{t("plan.price.col.model")}</th>
                  <th className="py-1.5 pr-3 text-right font-semibold">{t("plan.price.col.you")}</th>
                  <th className="py-1.5 pr-3 text-right font-semibold">{t("plan.price.col.market")}</th>
                  <th className="py-1.5 pr-3 text-right font-semibold">{t("plan.price.col.move")}</th>
                  <th className="py-1.5 text-right font-semibold">{t("plan.price.col.worth")}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {moves.map((m) => (
                  <tr key={`${m.brand}${m.model}`}>
                    <td className="py-2 pr-3 font-medium">{m.brand} {m.model}</td>
                    <td className="tabular py-2 pr-3 text-right">{fmt.money(m.our_price, false)}</td>
                    <td className="tabular text-muted-foreground py-2 pr-3 text-right">{fmt.money(m.median, false)}</td>
                    <td className={`tabular py-2 pr-3 text-right font-medium ${m.action === "lower" ? "text-destructive" : "text-success"}`}>
                      {t(`plan.price.${m.action}`)} → {fmt.money(m.suggested_price, false)}
                    </td>
                    <td className="tabular text-muted-foreground py-2 text-right text-xs">
                      {m.action === "raise"
                        ? t("plan.price.worth_raise", { amount: fmt.money(m.monthly_upside ?? 0, false) })
                        : t("plan.price.worth_lower", { amount: fmt.money(m.stock_giveup ?? 0, false), stock: fmt.num(m.stock) })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {stale && <p className="text-warning text-sm" role="status">{t("plan.price.stale", { days: p.age_days ?? 0 })}</p>}
      </Card>
      <Cta href="/pricing">{t("plan.price.open")}</Cta>
    </div>
  );
}

function WhyStep() {
  const { t } = usePresentation();
  const { data: me } = useMe();
  const available = new Set(me?.tabs ?? []);
  const explore = NAV.filter((n) => available.has(n.key) && n.key !== "tab.plan" && n.key !== "tab.forecasting" && n.key !== "tab.inventory");

  return (
    <div className="space-y-8">
      <RevenueStoryBlock />
      <StoresToLookAt />
      <ProfitBlock />
      <div className="space-y-2">
        <h3 className="text-sm font-semibold">{t("plan.step3.explore")}</h3>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {explore.map((n) => (
            <Link key={n.key} href={n.href} className="bg-card hover:bg-accent group flex items-start gap-3 rounded-xl border p-4 shadow-xs transition-colors">
              <n.icon className="text-primary mt-0.5 size-5 shrink-0" aria-hidden />
              <span className="min-w-0 space-y-0.5">
                <span className="flex items-center gap-1.5 text-sm font-medium">
                  {t(n.key)}
                  <ArrowRight className="size-3.5 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
                </span>
                <span className="text-muted-foreground block text-xs leading-relaxed">{t(`plan.explore.${n.key.replace("tab.", "")}`)}</span>
              </span>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}

/** The stores furthest behind their yearly target, each one click from its own page. */
function StoresToLookAt() {
  const { t } = usePresentation();
  const fmt = useFormat();
  const query = useDashboardQuery<Scorecard>("regional", "/api/regional/scorecard");
  if (query.isPending) return <PanelSkeleton height={110} />;
  const line = query.data?.behind_plan_pct ?? 90;
  const behind = (query.data?.rows ?? [])
    .filter((r) => r.attainment_pct !== null && r.attainment_pct < line)
    .sort((a, b) => (a.attainment_pct ?? 0) - (b.attainment_pct ?? 0))
    .slice(0, 3);
  if (behind.length === 0) return null;
  return (
    <div className="space-y-3">
      <h3 className="text-sm font-semibold">{t("plan.stores.title")}</h3>
      <Card>
        <ul className="divide-y">
          {behind.map((r) => (
            <li key={r.dealer_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium">{r.dealer_name}</span>
                <span className="text-destructive text-xs font-medium">{t("rg.of_target", { v: fmt.pct(r.attainment_pct, 0) })}</span>
              </span>
              <Link href={`/regional/${encodeURIComponent(r.dealer_id)}`} className="hover:bg-accent inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors">
                {t("plan.stores.open")}
                <ArrowRight className="size-3" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      </Card>
      <Cta href="/regional">{t("plan.stores.cta")}</Cta>
    </div>
  );
}

/** Where the money came from, in one line. The full breakdown (the parts that add up to the change) is on Comparative Analytics. */
function RevenueStoryBlock() {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const query = useDashboardQuery<RevenueStory>("cmp-story", "/api/comparison/revenue-story");
  const d = query.data;

  let body: ReactNode;
  if (query.isPending) {
    body = <PanelSkeleton height={60} />;
  } else if (!d || d.status !== "ok" || d.end == null || d.delta == null) {
    body = <p className="text-muted-foreground text-sm">{d?.status === "not_comparable" ? t("plan.story.unfair") : t("plan.story.none")}</p>;
  } else {
    const month = formatMonth((d.window_end ?? "").slice(0, 7), lang);
    const delta = d.delta;
    const flat = Math.abs(d.delta_pct ?? 0) < 0.5;
    const vars = { month, end: fmt.money(d.end), delta: fmt.money(Math.abs(delta)), pct: fmt.pct(d.delta_pct, 1, true) };
    body = <p className="text-[15px] leading-snug font-medium">{flat ? t("plan.story.flat", { month, end: fmt.money(d.end) }) : delta > 0 ? t("plan.story.up", vars) : t("plan.story.down", vars)}</p>;
  }

  return (
    <div className="space-y-3">
      <h3 className="text-sm font-semibold">{t("plan.story.title")}</h3>
      <Card className="space-y-4">{body}</Card>
      <Cta href="/comparison">{t("plan.story.cta")}</Cta>
    </div>
  );
}

/** What is helping or hurting profit: each play in money terms, grouped by which way the money moves, with where to look. */
function ProfitBlock() {
  const { t } = usePresentation();
  const fmt = useFormat();
  const recs = useRecommendations();
  const plays = recs.data?.plays ?? [];
  const notes = recs.data?.notes ?? [];
  const groups = DIRECTIONS.map((direction) => ({ direction, items: plays.filter((p) => p.direction === direction) })).filter((g) => g.items.length);
  const ungrouped = plays.filter((p) => !p.direction || !DIRECTIONS.includes(p.direction as Direction));

  const card = (p: Play, direction?: Direction) => {
    const dest = PLAY_TAB[p.category];
    const style = direction ? DIRECTION_STYLE[direction] : null;
    return (
      <li key={p.title} className="bg-card space-y-3 rounded-xl border border-l-4 px-4 py-3 shadow-xs" style={{ borderLeftColor: style?.color }}>
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <div className="min-w-0 flex-1 space-y-1">
            <p className="text-[15px] leading-snug font-medium">{p.money || p.title}</p>
            {p.why && <p className="text-muted-foreground text-sm leading-relaxed">{p.why}</p>}
          </div>
          <div className="shrink-0 text-right">
            <p className={`font-heading tabular text-2xl leading-tight font-semibold ${style?.text ?? ""}`}>{fmt.money(p.impact_amt)}</p>
            <p className="text-muted-foreground text-[11px]">{t("plan.step3.est")}</p>
          </div>
        </div>
        {dest && (
          <Link href={dest.href} className="hover:bg-accent inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors">
            {t("plan.step3.detail", { tab: t(dest.key) })}
            <ArrowRight className="size-3" aria-hidden />
          </Link>
        )}
      </li>
    );
  };

  return (
    <div className="space-y-3">
      <div className="space-y-0.5">
        <h3 className="text-sm font-semibold">{t("plan.step3.plays_title")}</h3>
      </div>
      {recs.isPending ? (
        <div className="space-y-2">
          <Skeleton className="h-20 w-full rounded-xl" />
          <Skeleton className="h-20 w-full rounded-xl" />
        </div>
      ) : (
        <>
          {groups.map(({ direction, items }) => (
            <section key={direction} className="space-y-2" aria-label={t(`plan.dir.${direction}.title`)}>
              <p className={`text-xs font-semibold tracking-[0.06em] uppercase ${DIRECTION_STYLE[direction].text}`}>
                {t(`plan.dir.${direction}.title`)}
                <span className="text-muted-foreground ml-2 font-normal tracking-normal normal-case">{t(`plan.dir.${direction}.sub`)}</span>
              </p>
              <ul className="space-y-2">{items.map((p) => card(p, direction))}</ul>
            </section>
          ))}
          {ungrouped.length > 0 && <ul className="space-y-2">{ungrouped.map((p) => card(p))}</ul>}
          {plays.length > 0 && <p className="text-muted-foreground text-xs">{t("plan.step3.note")}</p>}
          {notes.length > 0 && (
            <Card className="space-y-1.5">
              {plays.length > 0 && <p className="text-muted-foreground text-[11px] font-semibold tracking-[0.08em] uppercase">{t("plan.step3.checks")}</p>}
              <ul className="text-muted-foreground space-y-1 text-sm leading-relaxed">
                {notes.map((n) => (
                  <li key={n.key}>{n.text}</li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
