"use client";

import { ArrowRight, Check, Copy, Download, Search, Undo2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState, type ReactNode } from "react";
import { RegionMap } from "@/components/charts/region-map";
import { PanelSkeleton } from "@/components/data/chart-card";
import { DataTable, type Column } from "@/components/data/data-table";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Section } from "@/components/data/section";
import { EmptyState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { attainmentColor } from "@/lib/attainment";
import { downloadCsv } from "@/lib/csv";
import { createLocalSet } from "@/lib/local-set";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { Scorecard, StoreRow } from "@/lib/types";
import { STATUS_TONE, statusOf } from "./status";

const reviewed = createLocalSet("predictax.stores.reviewed");
const storeHref = (r: StoreRow) => `/regional/${encodeURIComponent(r.dealer_id)}`;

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

/** The group view of the stores: who needs attention (each one click from its own page), the footprint, and every store in one table. */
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

type Kind = "behind" | "sliding" | "ahead";

/** The way into any store: pick it and its own page opens, with that store's insights and action items. */
function StorePicker({ rows }: { rows: StoreRow[] }) {
  const { t } = usePresentation();
  const router = useRouter();
  const sorted = [...rows].sort((a, b) => a.dealer_name.localeCompare(b.dealer_name));
  return (
    <div className="bg-card flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border px-5 py-3.5 shadow-xs">
      <p className="text-sm font-medium">{t("rg.pick.label")}</p>
      <Select onValueChange={(id) => router.push(`/regional/${encodeURIComponent(id)}`)}>
        <SelectTrigger className="bg-background h-9 w-full max-w-sm rounded-full text-sm" aria-label={t("rg.pick.label")}>
          <SelectValue placeholder={t("rg.pick.placeholder", { n: rows.length })} />
        </SelectTrigger>
        <SelectContent className="max-h-80">
          {sorted.map((r) => (
            <SelectItem key={r.dealer_id} value={r.dealer_id}>
              {r.dealer_name}
              {r.city ? ` · ${r.city}` : ""}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

/** The few stores worth a card: furthest behind their target, going backwards against last year, and well ahead. */
function pickStores(rows: StoreRow[], behindLine: number): { kind: Kind; row: StoreRow }[] {
  const seen = new Set<string>();
  const out: { kind: Kind; row: StoreRow }[] = [];
  const take = (kind: Kind, list: StoreRow[], n: number) => {
    for (const row of list) {
      if (n === 0) break;
      if (seen.has(row.dealer_id)) continue;
      seen.add(row.dealer_id);
      out.push({ kind, row });
      n -= 1;
    }
  };
  const withTarget = rows.filter((r) => r.attainment_pct !== null);
  take("behind", withTarget.filter((r) => r.attainment_pct! < behindLine).sort((a, b) => a.attainment_pct! - b.attainment_pct!), 3);
  take("sliding", rows.filter((r) => r.yoy_units_pct !== null && r.yoy_units_pct < 0).sort((a, b) => a.yoy_units_pct! - b.yoy_units_pct!), 2);
  take("ahead", withTarget.filter((r) => r.attainment_pct! >= 100).sort((a, b) => b.attainment_pct! - a.attainment_pct!), 2);
  return out;
}

function Content({ data }: { data: Scorecard }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const { data: me } = useMe();
  const rows = data.rows;
  const withTarget = rows.filter((r) => r.attainment_pct !== null);
  const behindRows = withTarget.filter((r) => (r.attainment_pct ?? 100) < data.behind_plan_pct).sort((a, b) => (a.attainment_pct ?? 0) - (b.attainment_pct ?? 0));
  const behind = behindRows.length;
  const totalUnits = rows.reduce((sum, r) => sum + r.units_sold, 0);
  const located = rows.filter((r) => r.latitude !== null && r.longitude !== null && r.units_sold > 0);

  const ranked = [...withTarget].sort((a, b) => (a.attainment_pct ?? 0) - (b.attainment_pct ?? 0));
  const weakest = ranked[0];
  const strongest = ranked[ranked.length - 1];

  const attainments = withTarget.map((r) => r.attainment_pct ?? 0).sort((a, b) => a - b);
  const typical = attainments.length ? median(attainments) : null;
  const priorUnits = rows.reduce((sum, r) => sum + (r.yoy_units_pct === null ? r.units_sold : r.units_sold / (1 + r.yoy_units_pct / 100)), 0);
  const groupYoy = priorUnits > 0 ? (totalUnits / priorUnits - 1) * 100 : null;

  const headline =
    weakest && strongest
      ? t(behind > 1 ? "rg.head.behind" : behind === 1 ? "rg.head.behind_one" : "rg.head.ok", { n: behind, total: withTarget.length, best: strongest.dealer_name, pct: fmt.pct(strongest.attainment_pct, 0) })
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

  return (
    <div className="space-y-5">
      <PageHeading eyebrow={t("tab.regional")} headline={headline} />

      <StorePicker rows={rows} />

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

      <StoresToAct rows={rows} behindLine={data.behind_plan_pct} groupYoy={groupYoy} />

      {located.length > 0 && (
        <Section card title={t("rg.map.title")} description={t("rg.map.caption")} action={<Legend />}>
          <div className="grid items-start gap-6 lg:grid-cols-[5fr_7fr]">
            <RegionMap stores={located} country={me?.organisation.country} />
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
          </div>
        </Section>
      )}

      <AllStores rows={rows} behindLine={data.behind_plan_pct} />
    </div>
  );
}

/** Stores worth a look, each with its reason in plain numbers and the next step: its own page, its stock, a note, a reviewed mark. */
function StoresToAct({ rows, behindLine, groupYoy }: { rows: StoreRow[]; behindLine: number; groupYoy: number | null }) {
  const { t } = usePresentation();
  const picks = pickStores(rows, behindLine);
  return (
    <section className="bg-card space-y-4 rounded-2xl border p-5 shadow-xs" aria-label={t("rg.act.title")}>
      <div className="space-y-1">
        <h2 className="font-heading text-[17px] leading-tight font-semibold tracking-[-0.01em]">{t("rg.act.title")}</h2>
        <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">{t("rg.act.sub")}</p>
      </div>
      {picks.length === 0 ? (
        <p className="text-muted-foreground text-sm">{t("rg.act.none")}</p>
      ) : (
        <ul className="space-y-3">
          {picks.map((p) => (
            <StoreCard key={`${p.kind}:${p.row.dealer_id}`} kind={p.kind} row={p.row} groupYoy={groupYoy} />
          ))}
        </ul>
      )}
      <p className="text-muted-foreground text-xs">{t("cmp.watch.local")}</p>
    </section>
  );
}

function StoreCard({ kind, row: r, groupYoy }: { kind: Kind; row: StoreRow; groupYoy: number | null }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const marks = reviewed.useSet();
  const [copied, setCopied] = useState(false);
  const id = `${kind}:${r.dealer_id}:${Math.round(r.attainment_pct ?? r.yoy_units_pct ?? 0)}`;
  const done = marks.has(id);
  const target = r.annual_target_units ?? 0;
  const ttm = r.ttm_units ?? 0;
  const vars = {
    name: r.dealer_name,
    pct: fmt.pct(r.attainment_pct, 0),
    yoy: r.yoy_units_pct === null ? t("val.na") : fmt.pct(r.yoy_units_pct, 1, true),
    group: groupYoy === null ? t("val.na") : fmt.pct(groupYoy, 1, true),
    units: fmt.num(ttm),
    target: fmt.num(target),
    gap: fmt.num(Math.max(0, target - ttm)),
    prior: fmt.num(r.prior_ttm_units ?? 0),
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(t(`rg.act.note.${kind}`, vars));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };
  const tone = kind === "ahead" ? "bg-success/10 text-success" : "bg-destructive/10 text-destructive";

  return (
    <li className={cn("flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-start sm:justify-between", done && "opacity-60")}>
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn("inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold", tone)}>{t(`rg.act.tag.${kind}`)}</span>
          {done && <span className="text-muted-foreground text-[11px] font-medium">{t("cmp.act.reviewed")}</span>}
        </div>
        <h3 className="text-sm font-semibold">{t(`rg.act.${kind}.title`, vars)}</h3>
        <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">{t(`rg.act.${kind}.detail`, vars)}</p>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <Button asChild size="sm">
          <Link href={storeHref(r)}>
            {t("rg.act.open")} <ArrowRight />
          </Link>
        </Button>
        <Button asChild variant="outline" size="sm">
          <Link href={`/inventory?store=${encodeURIComponent(r.dealer_id)}`}>
            {t("rg.act.stock")} <ArrowRight />
          </Link>
        </Button>
        <Button variant="outline" size="sm" onClick={() => void copy()}>
          <Copy /> {copied ? t("cmp.act.copied") : t("cmp.act.copy")}
        </Button>
        <Button variant={done ? "ghost" : "secondary"} size="sm" onClick={() => reviewed.toggle(id)}>
          {done ? <Undo2 /> : <Check />} {done ? t("cmp.act.undo") : t("cmp.act.review")}
        </Button>
      </div>
    </li>
  );
}

/** Every store in one sortable table; the name opens that store's page. */
function AllStores({ rows, behindLine }: { rows: StoreRow[]; behindLine: number }) {
  const { t, tv } = usePresentation();
  const fmt = useFormat();
  const [query, setQuery] = useState(useSearchParams().get("q") ?? "");
  const needle = query.trim().toLowerCase();
  const matches = needle ? rows.filter((r) => [r.dealer_name, r.city, r.region, r.brand].some((v) => v?.toLowerCase().includes(needle))) : rows;
  const maxUnits = Math.max(1, ...rows.map((r) => r.units_sold));
  const yoy = (v: number | null) => (v === null ? t("val.na") : fmt.pct(v, 1, true));

  const columns: Column<StoreRow>[] = [
    {
      key: "store",
      header: t("rg.col.store"),
      cell: (r) => (
        <Link href={storeHref(r)} className="group block">
          <span className="font-medium group-hover:underline">{r.dealer_name}</span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
            <span className={cn("inline-flex rounded-full px-2 py-px text-[10px] font-semibold whitespace-nowrap", STATUS_TONE[statusOf(r, behindLine)])}>{t(`rg.status.${statusOf(r, behindLine)}`)}</span>
            <span className="text-muted-foreground">{[r.region, r.top_category ? t("rg.mostly", { cat: tv(r.top_category) }) : null].filter(Boolean).join(" · ")}</span>
          </span>
        </Link>
      ),
      sort: (r) => r.dealer_name,
    },
    {
      key: "units",
      header: t("rg.col.units"),
      align: "right",
      cell: (r) => (
        <span className="ml-auto block w-24 space-y-1">
          <span className="block font-medium">{fmt.num(r.units_sold)}</span>
          <span className="bg-muted block h-1 rounded-full" aria-hidden>
            <span className="bg-chart-1 block h-full rounded-full" style={{ width: `${(r.units_sold / maxUnits) * 100}%` }} />
          </span>
        </span>
      ),
      sort: (r) => r.units_sold,
    },
    { key: "revenue", header: t("rg.col.revenue"), align: "right", cell: (r) => fmt.money(r.revenue), sort: (r) => r.revenue },
    {
      key: "yoy",
      header: t("rg.col.yoy"),
      align: "right",
      cell: (r) => <span className={r.yoy_units_pct === null || Math.abs(r.yoy_units_pct) < 0.5 ? "text-muted-foreground" : r.yoy_units_pct > 0 ? "text-success" : "text-destructive"}>{yoy(r.yoy_units_pct)}</span>,
      sort: (r) => r.yoy_units_pct,
    },
    {
      key: "pace",
      header: t("rg.col.pace"),
      align: "right",
      cell: (r) => (r.attainment_pct === null ? "–" : <span style={{ color: attainmentColor(r.attainment_pct) }}>{fmt.pct(r.attainment_pct, 0)}</span>),
      sort: (r) => r.attainment_pct,
    },
    { key: "close", header: t("rg.col.close"), align: "right", cell: (r) => (r.close_rate === null ? "–" : fmt.pct(r.close_rate * 100, 0)), sort: (r) => r.close_rate },
    { key: "days", header: t("rg.col.days"), align: "right", cell: (r) => (r.avg_days_to_close === null ? "–" : fmt.num(r.avg_days_to_close, 0)), sort: (r) => r.avg_days_to_close },
    {
      key: "open",
      header: "",
      align: "right",
      cell: (r) => (
        <Button asChild variant="outline" size="sm" className="whitespace-nowrap">
          <Link href={storeHref(r)} aria-label={`${t("rg.act.open")}: ${r.dealer_name}`}>
            {t("rg.act.open")} <ArrowRight />
          </Link>
        </Button>
      ),
    },
  ];

  return (
    <Section
      card
      title={t("rg.score.title")}
      description={needle ? t("rg.search.count", { n: matches.length, total: rows.length }) : t("rg.all.sub", { n: rows.length })}
      action={
        <Button
          variant="outline"
          size="sm"
          onClick={() => downloadCsv("stores.csv", [t("rg.col.store"), t("rg.col.units"), t("rg.col.revenue"), t("rg.col.yoy"), t("rg.col.pace"), t("rg.col.close"), t("rg.col.days")], matches.map((r) => [r.dealer_name, r.units_sold, r.revenue, r.yoy_units_pct, r.attainment_pct, r.close_rate, r.avg_days_to_close]))}
        >
          <Download /> {t("app.export_csv")}
        </Button>
      }
    >
      <div className="space-y-4">
        <div className="relative">
          <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2" aria-hidden />
          <Input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("rg.search.placeholder")}
            aria-label={t("rg.search.placeholder")}
            className="bg-background h-10 rounded-full pl-10 shadow-xs"
          />
        </div>
        {matches.length === 0 ? (
          <EmptyState title={t("rg.search.none", { q: query.trim() })} />
        ) : (
          <DataTable columns={columns} rows={matches} rowKey={(r) => r.dealer_id} initialSort={{ key: "units", dir: "desc" }} pageSize={10} />
        )}
      </div>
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
