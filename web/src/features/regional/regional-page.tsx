"use client";

import { ChevronRight, Search } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { ChartFrame } from "@/components/charts/chart-frame";
import { RegionMap } from "@/components/charts/region-map";
import { PanelSkeleton } from "@/components/data/chart-card";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Section } from "@/components/data/section";
import { EmptyState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { attainmentColor } from "@/lib/attainment";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { Scorecard, StoreRow } from "@/lib/types";

const FIRST = 8;
const TOP = 10;

function Legend() {
  const { t } = usePresentation();
  return (
    <span className="text-muted-foreground inline-flex items-center gap-2 text-xs">
      <span>{t("rg.pace.behind")}</span>
      <span
        className="h-1.5 w-24 rounded-full"
        style={{ background: `linear-gradient(90deg, ${attainmentColor(84)}, ${attainmentColor(95)}, ${attainmentColor(104)})` }}
        aria-hidden
      />
      <span>{t("rg.pace.ahead")}</span>
    </span>
  );
}

export function RegionalPage() {
  const { t } = usePresentation();
  const query = useDashboardQuery<Scorecard>("regional", "/api/regional/scorecard");
  return (
    <QueryBoundary
      query={query}
      skeleton={
        <div className="space-y-5">
          <PanelSkeleton height={110} />
          <PanelSkeleton height={160} />
          <PanelSkeleton height={420} />
        </div>
      }
    >
      {(data) => (data.rows.length ? <Content data={data} /> : <PageHeading eyebrow={t("tab.regional")} headline={t("rg.empty")} />)}
    </QueryBoundary>
  );
}

const median = (sorted: number[]) => {
  const n = sorted.length;
  return n % 2 ? sorted[(n - 1) / 2]! : (sorted[n / 2 - 1]! + sorted[n / 2]!) / 2;
};
const quantile = (sorted: number[], q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * (sorted.length - 1) + 0.5))]!;

function Card({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div className={cn("bg-card space-y-3 rounded-2xl border p-5 shadow-xs", className)}>
      <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{label}</p>
      {children}
    </div>
  );
}

function Content({ data }: { data: Scorecard }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const { data: me } = useMe();
  const rows = data.rows;
  const withTarget = rows.filter((r) => r.attainment_pct !== null);
  const behindRows = withTarget.filter((r) => (r.attainment_pct ?? 100) < data.behind_plan_pct).sort((a, b) => (a.attainment_pct ?? 0) - (b.attainment_pct ?? 0));
  const behind = behindRows.length;
  const totalUnits = rows.reduce((sum, r) => sum + r.units_sold, 0);

  const located = rows.filter((r) => r.latitude !== null && r.longitude !== null && r.units_sold > 0);
  const byUnits = [...rows].sort((a, b) => b.units_sold - a.units_sold);

  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const searching = needle.length > 0;
  const matches = searching ? byUnits.filter((r) => [r.dealer_name, r.city, r.region, r.brand].some((v) => v?.toLowerCase().includes(needle))) : byUnits;

  const ranked = [...withTarget].sort((a, b) => (a.attainment_pct ?? 0) - (b.attainment_pct ?? 0));
  const weakest = ranked[0];
  const strongest = ranked[ranked.length - 1];
  const withYoy = rows.filter((r) => r.yoy_units_pct !== null);
  const growthRank = new Map([...withYoy].sort((a, b) => (b.yoy_units_pct ?? 0) - (a.yoy_units_pct ?? 0)).map((r, i) => [r.dealer_id, i + 1]));
  const targetRank = new Map([...ranked].reverse().map((r, i) => [r.dealer_id, i + 1]));
  const down = withYoy.filter((r) => (r.yoy_units_pct ?? 0) < 0).sort((a, b) => (a.yoy_units_pct ?? 0) - (b.yoy_units_pct ?? 0));

  const ordinal = (n: number) => {
    if (lang === "de") return `${n}.`;
    const rule = new Intl.PluralRules("en", { type: "ordinal" }).select(n);
    return `${n}${{ one: "st", two: "nd", few: "rd", other: "th" }[rule as "one" | "two" | "few" | "other"]}`;
  };
  const yoy = (v: number | null) => (v === null ? t("val.na") : fmt.pct(v, 1, true));

  const attainments = withTarget.map((r) => r.attainment_pct ?? 0).sort((a, b) => a - b);
  const typical = attainments.length ? median(attainments) : null;
  const priorUnits = rows.reduce((sum, r) => sum + (r.yoy_units_pct === null ? r.units_sold : r.units_sold / (1 + r.yoy_units_pct / 100)), 0);
  const groupYoy = priorUnits > 0 ? (totalUnits / priorUnits - 1) * 100 : null;

  const headline =
    weakest && strongest
      ? t(behind > 0 ? "rg.head.behind" : "rg.head.ok", { n: behind, total: withTarget.length, best: strongest.dealer_name, pct: fmt.pct(strongest.attainment_pct, 0) })
      : t("rg.head.none", { n: rows.length, units: fmt.num(totalUnits) });

  const states = useMemo(() => {
    const groups = new Map<string, { units: number; rooftops: number; behind: number }>();
    for (const r of rows) {
      const key = r.region ?? "–";
      const g = groups.get(key) ?? { units: 0, rooftops: 0, behind: 0 };
      g.units += r.units_sold;
      g.rooftops += 1;
      if (r.attainment_pct !== null && r.attainment_pct < data.behind_plan_pct) g.behind += 1;
      groups.set(key, g);
    }
    return [...groups.entries()].map(([name, g]) => ({ name, ...g })).sort((a, b) => b.units - a.units);
  }, [rows, data.behind_plan_pct]);

  const showInsight = weakest && strongest && weakest.yoy_units_pct !== null && strongest.yoy_units_pct !== null && weakest.yoy_units_pct > strongest.yoy_units_pct;

  return (
    <div className="space-y-5">
      <PageHeading eyebrow={t("tab.regional")} headline={headline} />

      <div className="grid gap-5 md:grid-cols-3">
        <Card label={t("rg.kpi.behind")}>
          <p className="flex items-baseline gap-2">
            <span className="font-heading tabular text-3xl leading-none font-semibold">{fmt.num(behind)}</span>
            <span className="text-muted-foreground text-sm">{t("rg.kpi.of_n", { total: withTarget.length })}</span>
          </p>
          <ul className="space-y-1 text-xs">
            {behindRows.slice(0, 3).map((r) => (
              <li key={r.dealer_id} className="flex items-center justify-between gap-3">
                <span className="truncate">{r.dealer_name}</span>
                <span className="tabular text-destructive font-medium">{fmt.pct(r.attainment_pct, 0)}</span>
              </li>
            ))}
            {behind === 0 && <li className="text-success">{t("ov.rec.on_track")}</li>}
          </ul>
        </Card>

        <Card label={t("rg.kpi.typical")}>
          {typical === null ? (
            <p className="text-muted-foreground text-sm">{t("rg.no_target")}</p>
          ) : (
            <>
              <p className="flex items-baseline gap-2">
                <span className="font-heading tabular text-3xl leading-none font-semibold">{fmt.pct(typical, 0)}</span>
                <span className="text-muted-foreground text-sm">{t("rg.value.pace")}</span>
              </p>
              <SpreadBar min={attainments[0]!} max={attainments[attainments.length - 1]!} q1={quantile(attainments, 0.25)} q3={quantile(attainments, 0.75)} mid={typical} label={t("rg.kpi.middle")} fmtPct={(v) => fmt.pct(v, 0)} />
            </>
          )}
        </Card>

        <Card label={t("rg.kpi.units")}>
          <p className="flex items-baseline gap-2">
            <span className="font-heading tabular text-3xl leading-none font-semibold">{fmt.num(totalUnits)}</span>
            {groupYoy !== null && (
              <span className={cn("tabular text-xs font-medium", groupYoy >= 0 ? "text-success" : "text-destructive")}>{fmt.pct(groupYoy, 1, true)}</span>
            )}
          </p>
          <p className="text-muted-foreground text-xs leading-relaxed">{t("rg.kpi.units_note", { n: rows.length, prior: fmt.num(priorUnits) })}</p>
        </Card>
      </div>

      {weakest && strongest && weakest.dealer_id !== strongest.dealer_id && (
        <Section card title={t("rg.read.title")} description={t("rg.read.caption", { weak: weakest.dealer_name, strong: strongest.dealer_name })}>
          <div className="space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <EndsList
                label={t("rg.ends.by_target")}
                rows={[
                  { rank: ordinal(targetRank.get(strongest.dealer_id) ?? 1), name: strongest.dealer_name, value: fmt.pct(strongest.attainment_pct, 0), tone: "positive" },
                  { rank: ordinal(targetRank.get(weakest.dealer_id) ?? rows.length), name: weakest.dealer_name, value: fmt.pct(weakest.attainment_pct, 0), tone: "negative" },
                ]}
              />
              <EndsList
                label={t("rg.ends.by_growth")}
                rows={[strongest, weakest]
                  .sort((a, b) => (b.yoy_units_pct ?? -Infinity) - (a.yoy_units_pct ?? -Infinity))
                  .map((r) => ({ rank: growthRank.has(r.dealer_id) ? ordinal(growthRank.get(r.dealer_id)!) : "–", name: r.dealer_name, value: yoy(r.yoy_units_pct), tone: (r.yoy_units_pct ?? 0) >= 0 ? ("positive" as const) : ("negative" as const) }))}
              />
            </div>
            {showInsight && (
              <p className="bg-primary/10 text-foreground/90 rounded-lg px-4 py-3 text-sm leading-relaxed">
                {t("rg.read.insight", { weak: weakest.dealer_name, strong: strongest.dealer_name, a: yoy(weakest.yoy_units_pct), b: yoy(strongest.yoy_units_pct) })}
              </p>
            )}
            <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 border-t pt-3 text-xs">
              <span className="text-[10px] font-medium tracking-[0.1em] uppercase">{t("rg.down.label")}</span>
              <span className="text-foreground">{down.length ? down.slice(0, 5).map((r) => r.dealer_name).join(" · ") : t("rg.down.none")}</span>
            </div>
          </div>
        </Section>
      )}

      {located.length > 0 && (
        <Section card title={t("rg.map.title")} description={t("rg.map.caption")} action={<Legend />}>
          <div className="grid items-start gap-6 lg:grid-cols-[5fr_7fr]">
            <RegionMap stores={located} country={me?.organisation.country} />
            <div className="min-w-0 space-y-4">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-muted-foreground border-b text-[10px] tracking-[0.1em] uppercase">
                    <th className="py-2 text-left font-medium">{t("rg.col.region")}</th>
                    <th className="py-2 text-right font-medium">{t("rg.col.units")}</th>
                    <th className="py-2 text-right font-medium">{t("rg.col.rooftops")}</th>
                    <th className="py-2 text-right font-medium">{t("rg.col.behind")}</th>
                  </tr>
                </thead>
                <tbody className="tabular divide-y">
                  {states.map((s) => (
                    <tr key={s.name}>
                      <td className="py-2.5">{s.name}</td>
                      <td className="py-2.5 text-right">{fmt.num(s.units)}</td>
                      <td className="py-2.5 text-right">{s.rooftops}</td>
                      <td className={cn("py-2.5 text-right", s.behind > 0 ? "text-destructive font-medium" : "text-muted-foreground")}>{s.behind}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot className="tabular border-t font-semibold">
                  <tr>
                    <td className="py-2.5">{t("rg.total")}</td>
                    <td className="py-2.5 text-right">{fmt.num(totalUnits)}</td>
                    <td className="py-2.5 text-right">{rows.length}</td>
                    <td className={cn("py-2.5 text-right", behind > 0 && "text-destructive")}>{behind}</td>
                  </tr>
                </tfoot>
              </table>
              {behind > 0 && (
                <div className="space-y-1.5 rounded-lg border p-3 text-xs">
                  <p className="text-destructive text-[10px] font-medium tracking-[0.1em] uppercase">{t("rg.behind.label", { n: behind })}</p>
                  {behindRows.map((r) => (
                    <p key={r.dealer_id} className="flex items-center justify-between gap-3">
                      <span className="truncate">{[r.dealer_name, r.region].filter(Boolean).join(" · ")}</span>
                      <span className="tabular text-destructive font-medium">{t("rg.of_target", { v: fmt.pct(r.attainment_pct, 0) })}</span>
                    </p>
                  ))}
                </div>
              )}
            </div>
          </div>
        </Section>
      )}

      <div className="relative">
        <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2" aria-hidden />
        <Input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("rg.search.placeholder")}
          aria-label={t("rg.search.placeholder")}
          className="bg-card h-10 rounded-full pl-10 shadow-xs"
        />
      </div>

      {matches.length === 0 ? (
        <EmptyState title={t("rg.search.none", { q: query.trim() })} />
      ) : (
        <>
          <ChartFrame
            card
            headline={t("rg.rank.title")}
            description={searching ? t("rg.search.count", { n: matches.length, total: rows.length }) : t("rg.rank.sub", { n: Math.min(FIRST, byUnits.length) })}
            csv={{ filename: "stores_by_units.csv", headers: [t("rg.col.store"), t("rg.col.units"), t("rg.col.pace")], rows: matches.map((r) => [r.dealer_name, r.units_sold, r.attainment_pct]) }}
          >
            {(height) => <RankList rows={matches} startOpen={height > 400} showAll={searching} />}
          </ChartFrame>

          <StoreScorecard rows={searching ? matches : byUnits.slice(0, TOP)} total={rows.length} searching={searching} />
        </>
      )}
    </div>
  );
}

function StoreScorecard({ rows: top, total, searching }: { rows: StoreRow[]; total: number; searching: boolean }) {
  const { t, tv } = usePresentation();
  const fmt = useFormat();
  const yoy = (v: number | null) => (v === null ? t("val.na") : fmt.pct(v, 1, true));
  const margin = (r: StoreRow) => (r.revenue > 0 ? (r.est_gross / r.revenue) * 100 : null);
  const extreme = (vals: (number | null)[], higherBetter: boolean) => {
    const nums = vals.filter((v): v is number => v !== null);
    if (nums.length < 3) return { best: null as number | null, worst: null as number | null };
    const hi = Math.max(...nums);
    const lo = Math.min(...nums);
    return higherBetter ? { best: hi, worst: lo } : { best: lo, worst: hi };
  };
  const tone = (v: number | null, e: { best: number | null; worst: number | null }) => (v === null ? "" : v === e.best ? "text-success font-medium" : v === e.worst ? "text-destructive font-medium" : "");
  const eMargin = extreme(top.map(margin), true);
  const eClose = extreme(top.map((r) => r.close_rate), true);
  const eDays = extreme(top.map((r) => r.avg_days_to_close), false);

  const sum = (f: (r: StoreRow) => number) => top.reduce((s, r) => s + f(r), 0);
  const avg = (vals: (number | null)[]) => {
    const nums = vals.filter((v): v is number => v !== null);
    return nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : null;
  };
  const revenue = sum((r) => r.revenue);
  const th = "py-2 text-right text-[11px] font-medium whitespace-nowrap";

  return (
    <Section card title={t("rg.score.title")} description={searching ? t("rg.search.count", { n: top.length, total }) : t("rg.score.sub", { n: Math.min(TOP, top.length), total })}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[56rem] text-sm">
          <thead>
            <tr className="text-muted-foreground text-[10px] tracking-[0.1em] uppercase">
              <th />
              <th colSpan={3} className="py-1 text-right font-medium">{t("rg.score.volume")}</th>
              <th colSpan={5} className="py-1 text-right font-medium">{t("rg.score.quality")}</th>
            </tr>
            <tr className="text-muted-foreground border-b">
              <th className="py-2 text-left text-[11px] font-medium">{t("rg.col.store")}</th>
              <th className={cn(th, "text-foreground")}>↓ {t("rg.col.units")}</th>
              <th className={th}>{t("rg.col.revenue")}</th>
              <th className={th}>{t("rg.col.yoy")}</th>
              <th className={th}>{t("rg.col.pace")}</th>
              <th className={th}>{t("rg.col.margin")}</th>
              <th className={th}>{t("rg.col.close")}</th>
              <th className={th}>{t("rg.col.days")}</th>
            </tr>
          </thead>
          <tbody className="tabular divide-y">
            {top.map((r) => {
              const m = margin(r);
              return (
                <tr key={r.dealer_id}>
                  <td className="py-2.5">
                    <p className="font-medium">{r.dealer_name}</p>
                    <p className="text-muted-foreground text-xs">{[r.region, r.top_category ? t("rg.mostly", { cat: tv(r.top_category) }) : null].filter(Boolean).join(" · ")}</p>
                  </td>
                  <td className="py-2.5 text-right font-medium">{fmt.num(r.units_sold)}</td>
                  <td className="py-2.5 text-right">{fmt.money(r.revenue)}</td>
                  <td className={cn("py-2.5 text-right", r.yoy_units_pct === null || Math.abs(r.yoy_units_pct) < 0.5 ? "text-muted-foreground" : r.yoy_units_pct > 0 ? "text-success" : "text-destructive")}>{yoy(r.yoy_units_pct)}</td>
                  <td className="py-2.5 text-right">{r.attainment_pct === null ? "–" : fmt.pct(r.attainment_pct, 0)}</td>
                  <td className={cn("py-2.5 text-right", tone(m, eMargin))}>{m === null ? "–" : fmt.pct(m, 1)}</td>
                  <td className={cn("py-2.5 text-right", tone(r.close_rate, eClose))}>{r.close_rate === null ? "–" : fmt.pct(r.close_rate * 100, 0)}</td>
                  <td className={cn("py-2.5 text-right", tone(r.avg_days_to_close, eDays))}>{r.avg_days_to_close === null ? "–" : fmt.num(r.avg_days_to_close, 0)}</td>
                </tr>
              );
            })}
          </tbody>
          <tfoot className="tabular border-t font-semibold">
            <tr>
              <td className="py-2.5">{t("rg.score.these", { n: top.length })}</td>
              <td className="py-2.5 text-right">{fmt.num(sum((r) => r.units_sold))}</td>
              <td className="py-2.5 text-right">{fmt.money(revenue)}</td>
              <td className="text-muted-foreground py-2.5 text-right">–</td>
              <td className="py-2.5 text-right">{avg(top.map((r) => r.attainment_pct)) === null ? "–" : fmt.pct(avg(top.map((r) => r.attainment_pct)), 0)}</td>
              <td className="py-2.5 text-right">{revenue > 0 ? fmt.pct((sum((r) => r.est_gross) / revenue) * 100, 1) : "–"}</td>
              <td className="py-2.5 text-right">{avg(top.map((r) => r.close_rate)) === null ? "–" : fmt.pct(avg(top.map((r) => r.close_rate))! * 100, 0)}</td>
              <td className="py-2.5 text-right">{avg(top.map((r) => r.avg_days_to_close)) === null ? "–" : fmt.num(avg(top.map((r) => r.avg_days_to_close))!, 0)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="text-muted-foreground mt-3 text-[11px]">{t("rg.score.note")}</p>
    </Section>
  );
}

/** Where the group's pace sits: the full spread as a track, the middle half as a bar, the median ticked. */
function SpreadBar({ min, max, q1, q3, mid, label, fmtPct }: { min: number; max: number; q1: number; q3: number; mid: number; label: string; fmtPct: (v: number) => string }) {
  const span = max - min || 1;
  const at = (v: number) => `${((v - min) / span) * 100}%`;
  return (
    <div className="space-y-1.5">
      <div className="bg-muted relative h-1.5 rounded-full">
        <div className="bg-primary/40 absolute inset-y-0 rounded-full" style={{ left: at(q1), width: `${((q3 - q1) / span) * 100}%` }} />
        <div className="bg-foreground absolute -inset-y-1 w-0.5 rounded-full" style={{ left: at(mid) }} />
      </div>
      <div className="text-muted-foreground tabular flex justify-between text-[10px]">
        <span>{fmtPct(min)}</span>
        <span>{label}</span>
        <span>{fmtPct(max)}</span>
      </div>
    </div>
  );
}

function EndsList({ label, rows }: { label: string; rows: { rank: string; name: string; value: string; tone: "positive" | "negative" }[] }) {
  return (
    <div className="space-y-2 rounded-lg border p-4">
      <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{label}</p>
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.name} className="grid grid-cols-[2.5rem_minmax(0,1fr)_auto] items-center gap-2 text-sm">
            <span className="text-muted-foreground text-xs">{r.rank}</span>
            <span className="truncate font-medium">{r.name}</span>
            <span className={cn("tabular font-semibold", r.tone === "positive" ? "text-success" : "text-destructive")}>{r.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Rooftops ranked by units as plain horizontal bars: the first few, with a way to see them all. */
function RankList({ rows, startOpen, showAll }: { rows: StoreRow[]; startOpen: boolean; showAll: boolean }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const [open, setOpen] = useState(startOpen);
  const shown = open || showAll ? rows : rows.slice(0, FIRST);
  const rest = showAll ? [] : rows.slice(FIRST);
  const max = Math.max(1, ...rows.map((r) => r.units_sold));
  return (
    <div className="space-y-4">
      <ol className="space-y-3">
        {shown.map((r) => (
          <li key={r.dealer_id} className="grid grid-cols-[minmax(0,10rem)_minmax(0,1fr)_3.5rem] items-center gap-x-4 sm:grid-cols-[minmax(0,15rem)_minmax(0,1fr)_4rem]">
            <span className="truncate text-xs font-medium">{r.dealer_name}</span>
            <span className="relative block h-2.5">
              <span className="bg-chart-1 absolute inset-y-0 left-0 rounded-full" style={{ width: `${(r.units_sold / max) * 100}%` }} />
            </span>
            <span className="tabular text-right text-xs">{fmt.num(r.units_sold)}</span>
          </li>
        ))}
      </ol>
      {rest.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
          <p className="text-muted-foreground text-xs">
            {t("rg.rank.rest", { n: rest.length, min: fmt.num(rest[rest.length - 1]!.units_sold), max: fmt.num(rest[0]!.units_sold) })}
          </p>
          <Button variant="secondary" size="sm" className="bg-primary/10 text-primary hover:bg-primary/15 gap-1 rounded-lg" onClick={() => setOpen((v) => !v)}>
            {open ? t("rg.rank.fewer", { n: FIRST }) : t("rg.rank.see_all", { n: rows.length })}
            <ChevronRight className={cn("size-4 transition-transform", open && "-rotate-90")} aria-hidden />
          </Button>
        </div>
      )}
    </div>
  );
}
