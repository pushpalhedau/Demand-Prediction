"use client";

import { ArrowLeft, ArrowRight, ChevronLeft, ChevronRight, Package, Target, TrendingDown, TrendingUp, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { EmptyState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Bars, YearChart } from "@/features/comparison/comparison-page";
import { RevenueStory } from "@/features/comparison/revenue-story";
import { ActionQueue } from "@/features/inventory/action-queue";
import { useStockPlan } from "@/features/inventory/decisions";
import { Cta, ForecastStep, StaleBanner, Step, usePlanForecast } from "@/features/plan/plan-page";
import { STATUS_TONE, statusOf } from "@/features/regional/status";
import { formatDate } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import { useStoreDetail } from "@/lib/stores";
import type { Measure, Scorecard, StoreDetail, StoreRow, Tracking } from "@/lib/types";
import { cn } from "@/lib/utils";

const storeHref = (id: string) => `/regional/${encodeURIComponent(id)}`;

/**
 * One rooftop on its own page: who it is and where it stands, what needs attention now, its figures against the group, then the
 * Monthly Plan's three steps for this store alone (what will sell, what to do about stock, why it matters) and the stores most like
 * it. Every figure reads the same calculations as the group pages, restricted to the store by the address.
 */
export function StorePage({ id }: { id: string }) {
  const { t } = usePresentation();
  const detail = useStoreDetail(id);
  if (detail.isPending) {
    return (
      <div className="space-y-6">
        <PanelSkeleton height={170} />
        <PanelSkeleton height={120} />
        <PanelSkeleton height={160} />
      </div>
    );
  }
  if (detail.isError || !detail.data) {
    return (
      <div className="space-y-6">
        <h1 className="font-heading text-2xl font-semibold">{t("st.notfound")}</h1>
        <Cta href="/regional">{t("st.back")}</Cta>
      </div>
    );
  }
  return <Content d={detail.data} />;
}

function Content({ d }: { d: StoreDetail }) {
  const { t } = usePresentation();
  const forecast = usePlanForecast();
  const scorecard = useDashboardQuery<Scorecard>("regional", "/api/regional/scorecard");
  const fresh = forecast.data?.freshness;
  const rows = scorecard.data?.rows ?? [];

  return (
    <div className="space-y-8">
      <Hero d={d} rows={rows} />
      <Attention d={d} />
      <Kpis d={d} />
      {fresh?.stale && fresh.as_of ? <StaleBanner fresh={fresh} /> : null}
      <Sections />

      <div>
        <Step n={1} id="forecast" title={t("plan.step1.title")} sub={t("st.step1.sub")}>
          <ForecastStep query={forecast} />
        </Step>
        <Step n={2} id="act" title={t("st.step2.title")} sub={t("st.step2.sub")}>
          <ActionQueue />
          <Cta href={`/inventory?store=${encodeURIComponent(d.store.dealer_id)}`}>{t("st.step2.cta")}</Cta>
        </Step>
        <Step n={3} id="why" title={t("st.step3.title")} sub={t("st.step3.sub")} last>
          <StoreYear />
        </Step>
      </div>

      <Peers d={d} rows={rows} />

      <div className="flex flex-wrap gap-3 border-t pt-6">
        <Cta href="/comparison">{t("st.foot.compare")}</Cta>
        <Cta href="/plan">{t("st.foot.plan")}</Cta>
        <Cta href="/regional">{t("st.back")}</Cta>
      </div>
    </div>
  );
}

/* ── who it is and where it stands ───────────────────────────────────────────────────────────────────────────── */

function Hero({ d, rows }: { d: StoreDetail; rows: StoreRow[] }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const { data: me } = useMe();
  const s = d.store;
  const status = statusOf(s, d.behind_plan_pct);
  const yoy = (v: number | null) => (v === null ? t("val.na") : fmt.pct(v, 1, true));

  const lead =
    s.attainment_pct !== null && s.yoy_units_pct !== null
      ? t("st.head.full", { name: s.dealer_name, pace: fmt.pct(s.attainment_pct, 0), yoy: yoy(s.yoy_units_pct), group: yoy(d.group.yoy_units_pct) })
      : s.yoy_units_pct !== null
        ? t("st.head.notarget", { name: s.dealer_name, yoy: yoy(s.yoy_units_pct), group: yoy(d.group.yoy_units_pct) })
        : t("st.head.units", { name: s.dealer_name, units: fmt.num(s.units_sold) });

  // previous / next store in the order the group page lists them (most units first)
  const ordered = [...rows].sort((a, b) => b.units_sold - a.units_sold);
  const at = ordered.findIndex((r) => r.dealer_id === s.dealer_id);
  const prev = at > 0 ? ordered[at - 1] : undefined;
  const next = at >= 0 && at < ordered.length - 1 ? ordered[at + 1] : undefined;

  const where = [s.brand, s.city, s.region].filter(Boolean).join(" · ");
  const asOf = me?.data_range.to ? t("ov.meta.asof", { date: formatDate(me.data_range.to, lang) }) : null;
  const facts = [where, asOf, me?.organisation.currency].filter(Boolean).join(" · ");
  const pill = (key: string, rank: number | null, n: number) =>
    rank === null ? null : <span key={key} className="bg-muted text-muted-foreground rounded-full px-2.5 py-0.5 text-[11px] font-medium">{t(`st.rankchip.${key}`, { rank, n })}</span>;

  return (
    <header className="bg-card space-y-4 rounded-2xl border p-5 shadow-xs sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button asChild variant="ghost" size="sm" className="-ml-2">
          <Link href="/regional">
            <ArrowLeft /> {t("st.back")}
          </Link>
        </Button>
        {(prev || next) && (
          <div className="flex items-center gap-1.5">
            <span className="text-muted-foreground mr-1 hidden text-xs sm:inline">{at >= 0 ? t("st.nav.pos", { i: at + 1, n: ordered.length }) : ""}</span>
            {prev ? (
              <Button asChild variant="outline" size="sm">
                <Link href={storeHref(prev.dealer_id)} title={prev.dealer_name}>
                  <ChevronLeft /> {t("st.nav.prev")}
                </Link>
              </Button>
            ) : (
              <Button variant="outline" size="sm" disabled>
                <ChevronLeft /> {t("st.nav.prev")}
              </Button>
            )}
            {next ? (
              <Button asChild variant="outline" size="sm">
                <Link href={storeHref(next.dealer_id)} title={next.dealer_name}>
                  {t("st.nav.next")} <ChevronRight />
                </Link>
              </Button>
            ) : (
              <Button variant="outline" size="sm" disabled>
                {t("st.nav.next")} <ChevronRight />
              </Button>
            )}
          </div>
        )}
      </div>

      <div className="space-y-2">
        <p className="text-muted-foreground text-[11px] font-semibold tracking-[0.1em] uppercase">{t("tab.regional")}</p>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h1 className="font-heading text-[1.65rem] leading-[1.15] font-semibold tracking-[-0.02em] sm:text-3xl">{s.dealer_name}</h1>
          <span className={cn("inline-flex rounded-full px-3 py-1 text-xs font-semibold whitespace-nowrap", STATUS_TONE[status])}>{t(`rg.status.${status}`)}</span>
        </div>
        {facts && <p className="text-muted-foreground text-xs">{facts}</p>}
      </div>

      <p className="max-w-3xl text-[15px] leading-relaxed">{lead}</p>

      <div className="flex flex-wrap gap-2">
        {pill("units", d.rank.units, d.n_stores)}
        {pill("pace", d.rank.pace, d.rank.n_pace)}
        {pill("growth", d.rank.growth, d.rank.n_growth)}
      </div>
    </header>
  );
}

/* ── what needs attention ────────────────────────────────────────────────────────────────────────────────────── */

type Tone = "bad" | "good" | "neutral";
const TONE_STYLE: Record<Tone, string> = {
  bad: "border-destructive/40 bg-destructive/5",
  good: "border-success/40 bg-success/5",
  neutral: "",
};
const TONE_ICON: Record<Tone, string> = { bad: "text-destructive", good: "text-success", neutral: "text-muted-foreground" };

function Attention({ d }: { d: StoreDetail }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const { query } = useStockPlan();
  const s = d.store;
  const plan = query.data;
  const sum = plan?.actions_summary;
  const cards: { key: string; tone: Tone; icon: LucideIcon; title: string; detail: string; href: string }[] = [];

  const target = s.annual_target_units ?? 0;
  const ttm = s.ttm_units ?? 0;
  if (target > 0) {
    const gap = target - ttm;
    const vars = { ttm: fmt.num(ttm), target: fmt.num(target), pct: fmt.pct(s.attainment_pct, 0), gap: fmt.num(Math.abs(gap)) };
    cards.push({
      key: "target",
      tone: gap > 0 ? ((s.attainment_pct ?? 100) < d.behind_plan_pct ? "bad" : "neutral") : "good",
      icon: Target,
      title: gap > 0 ? t("st.attn.target.short", vars) : t("st.attn.target.past", vars),
      detail: t("st.attn.target.detail", vars),
      href: "#forecast",
    });
  }
  if (s.yoy_units_pct !== null && d.group.yoy_units_pct !== null) {
    const diff = s.yoy_units_pct - d.group.yoy_units_pct;
    const kind = diff <= -1 ? "slower" : diff >= 1 ? "faster" : "level";
    cards.push({
      key: "growth",
      tone: kind === "slower" ? "bad" : kind === "faster" ? "good" : "neutral",
      icon: kind === "slower" ? TrendingDown : TrendingUp,
      title: t(`st.attn.growth.${kind}`),
      detail: t("st.attn.growth.detail", { yoy: fmt.pct(s.yoy_units_pct, 1, true), group: fmt.pct(d.group.yoy_units_pct, 1, true) }),
      href: "#why",
    });
  }
  if (sum) {
    const risk = sum.gross_at_risk > 0 ? ` ${t("st.attn.stock.risk", { gross: fmt.money(sum.gross_at_risk) })}` : "";
    cards.push(
      sum.total > 0
        ? {
            key: "stock",
            tone: sum.gross_at_risk > 0 ? "bad" : "neutral",
            icon: Package,
            title: t("st.attn.stock", { n: sum.total }),
            detail: `${t("ia.counts", { order: sum.order, transfer: sum.transfer, defer: sum.defer, clear: sum.clear })}.${risk}`,
            href: "#act",
          }
        : { key: "stock", tone: "good", icon: Package, title: t("st.attn.stock.none"), detail: t("st.attn.stock.none_detail"), href: "#act" },
    );
  }
  if (cards.length === 0) return null;

  return (
    <section aria-label={t("st.attn.title")} className="space-y-3">
      <h2 className="font-heading text-lg font-semibold tracking-[-0.01em]">{t("st.attn.title")}</h2>
      <div className="grid gap-4 md:grid-cols-3">
        {cards.map((c) => (
          <a key={c.key} href={c.href} className={cn("hover:bg-accent/40 group flex flex-col gap-2 rounded-2xl border p-4 shadow-xs transition-colors", TONE_STYLE[c.tone])}>
            <span className="flex items-start gap-3">
              <c.icon className={cn("mt-0.5 size-5 shrink-0", TONE_ICON[c.tone])} aria-hidden />
              <span className="min-w-0 space-y-1">
                <span className="block text-sm leading-snug font-semibold">{c.title}</span>
                <span className="text-muted-foreground block text-xs leading-relaxed">{c.detail}</span>
              </span>
            </span>
            <span className="text-primary mt-auto inline-flex items-center gap-1 pl-8 text-xs font-medium">
              {t("st.attn.see")} <ArrowRight className="size-3 transition-transform group-hover:translate-x-0.5" aria-hidden />
            </span>
          </a>
        ))}
      </div>
    </section>
  );
}

/* ── its figures against the group ───────────────────────────────────────────────────────────────────────────── */

function Kpis({ d }: { d: StoreDetail }) {
  const { t, tv } = usePresentation();
  const fmt = useFormat();
  const s = d.store;
  const yoy = (v: number | null) => (v === null ? t("val.na") : fmt.pct(v, 1, true));

  const closeDiff = s.close_rate !== null && d.group.close_rate !== null ? (s.close_rate - d.group.close_rate) * 100 : null;
  const daysDiff = s.avg_days_to_close !== null && d.group.avg_days_to_close !== null ? d.group.avg_days_to_close - s.avg_days_to_close : null; // positive = faster
  const growthDiff = s.yoy_units_pct !== null && d.group.yoy_units_pct !== null ? s.yoy_units_pct - d.group.yoy_units_pct : null;
  const target = s.annual_target_units ?? 0;
  const ttm = s.ttm_units ?? 0;
  // a difference of exactly one point or day reads "1 point", "1 day": the singular phrasing has its own keys (suffix _one)
  const lead = (v: number | null, up: string, down: string, digits = 0) => {
    if (v === null || Math.abs(v) < 0.5) return null;
    const shown = Number(Math.abs(v).toFixed(digits));
    const key = (v > 0 ? up : down) + (shown === 1 ? "_one" : "");
    return { text: t(key, { v: fmt.num(Math.abs(v), digits) }), good: v > 0 };
  };

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
      <Kpi
        label={t("st.kpi.units")}
        value={fmt.num(s.units_sold)}
        notes={[t("st.sub.revenue", { money: fmt.money(s.revenue) }), s.top_category ? t("rg.mostly", { cat: tv(s.top_category) }) : null]}
      />
      <Kpi
        label={t("st.kpi.pace")}
        value={s.attainment_pct === null ? t("val.na") : fmt.pct(s.attainment_pct, 0)}
        tone={s.attainment_pct === null ? undefined : s.attainment_pct < d.behind_plan_pct ? "bad" : "good"}
        bar={s.attainment_pct === null ? undefined : { value: s.attainment_pct, marker: d.group.median_attainment_pct }}
        notes={[target > 0 ? t("st.sub.target", { ttm: fmt.num(ttm), target: fmt.num(target) }) : null, d.group.median_attainment_pct === null ? null : t("st.vs.median", { v: fmt.pct(d.group.median_attainment_pct, 0) })]}
      />
      <Kpi
        label={t("st.kpi.growth")}
        value={yoy(s.yoy_units_pct)}
        tone={growthDiff === null ? undefined : growthDiff >= 0 ? "good" : "bad"}
        notes={[t("st.vs.group", { v: yoy(d.group.yoy_units_pct) }), lead(growthDiff, "st.lead.points_up", "st.lead.points_down", 1)?.text ?? null]}
      />
      <Kpi
        label={t("st.kpi.close")}
        value={s.close_rate === null ? t("val.na") : fmt.pct(s.close_rate * 100, 0)}
        tone={closeDiff === null || Math.abs(closeDiff) < 0.5 ? undefined : closeDiff > 0 ? "good" : "bad"}
        notes={[d.group.close_rate === null ? null : t("st.vs.group", { v: fmt.pct(d.group.close_rate * 100, 0) }), lead(closeDiff, "st.lead.points_up", "st.lead.points_down")?.text ?? null]}
      />
      <Kpi
        label={t("st.kpi.days")}
        value={s.avg_days_to_close === null ? t("val.na") : fmt.num(s.avg_days_to_close, 0)}
        tone={daysDiff === null || Math.abs(daysDiff) < 0.5 ? undefined : daysDiff > 0 ? "good" : "bad"}
        notes={[d.group.avg_days_to_close === null ? null : t("st.vs.group", { v: fmt.num(d.group.avg_days_to_close, 0) }), lead(daysDiff, "st.lead.days_faster", "st.lead.days_slower")?.text ?? null]}
      />
    </div>
  );
}

function Kpi({ label, value, notes, tone, bar }: { label: string; value: string; notes: (string | null)[]; tone?: "good" | "bad"; bar?: { value: number; marker: number | null } }) {
  const scale = 120; // the bar runs 0 to 120% of target; the tick marks 100%
  return (
    <div className="bg-card flex flex-col gap-2 rounded-2xl border p-5 shadow-xs">
      <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{label}</p>
      <p className={cn("font-heading tabular text-3xl leading-none font-semibold tracking-[-0.02em]", tone === "good" && "text-success", tone === "bad" && "text-destructive")}>{value}</p>
      {bar && (
        <div className="bg-muted relative mt-1 h-1.5 rounded-full" role="img" aria-label={value}>
          <div className={cn("absolute inset-y-0 left-0 rounded-full", tone === "bad" ? "bg-destructive" : "bg-success")} style={{ width: `${Math.min(100, (bar.value / scale) * 100)}%` }} />
          <div className="bg-foreground absolute -inset-y-1 w-0.5 rounded-full" style={{ left: `${(100 / scale) * 100}%` }} />
          {bar.marker !== null && <div className="bg-muted-foreground absolute -inset-y-0.5 w-px" style={{ left: `${Math.min(100, (bar.marker / scale) * 100)}%` }} />}
        </div>
      )}
      <div className="text-muted-foreground space-y-0.5 text-xs">
        {notes.filter((n): n is string => Boolean(n)).map((n) => (
          <p key={n}>{n}</p>
        ))}
      </div>
    </div>
  );
}

/** Jump links to the sections below. */
function Sections() {
  const { t } = usePresentation();
  const items = [
    ["forecast", t("plan.rail.forecast")],
    ["act", t("plan.rail.act")],
    ["why", t("plan.rail.why")],
    ["peers", t("st.rail.peers")],
  ] as const;
  return (
    <nav aria-label={t("st.rail.label")} className="flex flex-wrap gap-2">
      {items.map(([id, label], i) => (
        <a key={id} href={`#${id}`} className="bg-card hover:bg-accent flex items-center gap-2 rounded-full border py-1 pr-4 pl-1 text-sm font-medium shadow-xs transition-colors">
          <span className="brand-gradient flex size-6 items-center justify-center rounded-full text-xs font-semibold text-white" aria-hidden>{i + 1}</span>
          {label}
        </a>
      ))}
    </nav>
  );
}

/* ── the year, and the stores most like this one ─────────────────────────────────────────────────────────────── */

/** This store's year against last, where the change came from, and the segment split. */
function StoreYear() {
  const { t } = usePresentation();
  const [measure, setMeasure] = useState<Measure>("units");
  const query = useDashboardQuery<Tracking>("cmp-tracking", "/api/comparison/tracking", { params: { measure } });
  const toggle: ReactNode = (
    <ToggleGroup type="single" variant="outline" size="sm" value={measure} onValueChange={(v) => v && setMeasure(v as Measure)} aria-label={t("cmp.measure")}>
      <ToggleGroupItem value="units">{t("sa.fc.units")}</ToggleGroupItem>
      <ToggleGroupItem value="revenue">{t("sa.fc.revenue")}</ToggleGroupItem>
    </ToggleGroup>
  );
  const d = query.data;
  return (
    <div className="space-y-6">
      <div className="flex justify-end">{toggle}</div>
      {query.isPending ? (
        <PanelSkeleton height={320} />
      ) : d && d.status === "ok" && d.rows && d.year ? (
        <YearChart data={d} measure={measure} />
      ) : (
        <EmptyState title={t("cmp.no_history")} />
      )}
      <RevenueStory />
      <Bars measure={measure} dimension="category" />
    </div>
  );
}

/** The other stores of the same brand (or, failing that, the same region), each one click away. */
function Peers({ d, rows }: { d: StoreDetail; rows: StoreRow[] }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const s = d.store;
  const sameBrand = rows.filter((r) => r.dealer_id !== s.dealer_id && r.brand === s.brand);
  const sameRegion = rows.filter((r) => r.dealer_id !== s.dealer_id && r.region !== null && r.region === s.region);
  const byBrand = sameBrand.length >= 2;
  const peers = (byBrand ? sameBrand : sameRegion).sort((a, b) => b.units_sold - a.units_sold).slice(0, 5);
  if (peers.length === 0) return null;

  return (
    <section id="peers" aria-label={t("st.peers.title")} className="bg-card scroll-mt-20 space-y-3 rounded-2xl border p-5 shadow-xs">
      <div className="space-y-1">
        <h2 className="font-heading text-lg font-semibold tracking-[-0.01em]">{t("st.peers.title")}</h2>
        <p className="text-muted-foreground text-sm">{byBrand ? t("st.peers.sub_brand", { brand: s.brand }) : t("st.peers.sub_region", { region: s.region ?? "" })}</p>
      </div>
      <ul className="divide-y">
        {peers.map((r) => {
          const status = statusOf(r, d.behind_plan_pct);
          return (
            <li key={r.dealer_id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
              <span className="min-w-0 space-y-1">
                <span className="block truncate text-sm font-medium">{r.dealer_name}</span>
                <span className={cn("inline-flex rounded-full px-2 py-px text-[10px] font-semibold", STATUS_TONE[status])}>{t(`rg.status.${status}`)}</span>
              </span>
              <span className="tabular text-muted-foreground flex items-center gap-5 text-xs">
                <span>{t("st.peers.units", { v: fmt.num(r.units_sold) })}</span>
                <span>{r.attainment_pct === null ? "–" : t("rg.of_target", { v: fmt.pct(r.attainment_pct, 0) })}</span>
                <span className={r.yoy_units_pct === null ? "" : r.yoy_units_pct >= 0 ? "text-success" : "text-destructive"}>{r.yoy_units_pct === null ? "–" : fmt.pct(r.yoy_units_pct, 1, true)}</span>
              </span>
              <Button asChild variant="outline" size="sm">
                <Link href={storeHref(r.dealer_id)}>
                  {t("rg.act.open")} <ArrowRight />
                </Link>
              </Button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
