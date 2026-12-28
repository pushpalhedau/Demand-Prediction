"use client";

import { MarketPulse } from "@/features/sentiment/market-pulse";
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { DataTable, type Column } from "@/components/data/data-table";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Section } from "@/components/data/section";
import { EmptyState } from "@/components/data/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { formatDate } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, usePresentation } from "@/lib/session";
import type { PriceListing, PriceRow, PricingDetail, PricingOverview } from "@/lib/types";
import { cn } from "@/lib/utils";

const ABOVE_TOLERANCE_PCT = 2;

export function PricingPage() {
  const { t } = usePresentation();
  const query = useDashboardQuery<PricingOverview>("pricing", "/api/pricing/overview");
  const [selected, setSelected] = useState<PriceRow | null>(null);

  return (
    <QueryBoundary
      query={query}
      skeleton={
        <div className="space-y-8">
          <PageHeading eyebrow={t("tab.pricing")} headline={t("tab.pricing")} />
          <PanelSkeleton height={420} />
        </div>
      }
    >
      {(d) => <Content data={d} onOpen={setSelected} selected={selected} onClose={() => setSelected(null)} />}
    </QueryBoundary>
  );
}

function Content({ data: d, onOpen, selected, onClose }: { data: PricingOverview; onOpen: (r: PriceRow) => void; selected: PriceRow | null; onClose: () => void }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const compared = d.rows.filter((r) => r.rec.action !== "insufficient");

  const priority = [...compared]
    .filter((r) => r.rec.action === "lower" || r.rec.action === "raise")
    .sort((a, b) => Math.abs(b.rec.change ?? 0) * b.units - Math.abs(a.rec.change ?? 0) * a.units)
    .slice(0, 5);

  return (
    <div className="space-y-8">
      <PageHeading eyebrow="" headline={t("tab.pricing")} />
      <MarketPulse context="pricing" />
      {d.status === "ok" && (
        <>
          {priority.length > 0 && (
            <Section title={t("pr.priority.title")}>
              <ul className="space-y-2">
                {priority.map((r) => (
                  <li key={`${r.brand}|${r.model}`} className="bg-card flex flex-wrap items-start gap-3 rounded-lg border p-3 text-sm">
                    <ActionBadge row={r} />
                    <p className="min-w-[16rem] flex-1 leading-relaxed">{sentence(r, t, fmt)}</p>
                    <Button variant="ghost" size="sm" onClick={() => onOpen(r)}>
                      {t("pr.detail.open")}
                    </Button>
                  </li>
                ))}
              </ul>
            </Section>
          )}
          <Section title={t("pr.table.title")}>
            <ComparisonTable rows={[...d.rows].sort((a, b) => Number(Boolean(b.market.median)) - Number(Boolean(a.market.median)))} onOpen={onOpen} lang={lang} />
            <p className="text-muted-foreground mt-3 text-xs">
              {t("pr.assume", { cost: fmt.pct(d.assumptions.est_cost_pct_of_msrp * 100, 0), margin: fmt.pct(d.assumptions.min_margin_pct * 100, 0) })}
            </p>
          </Section>
        </>
      )}
      <Sheet open={selected !== null} onOpenChange={(open) => !open && onClose()}>
        <SheetContent className="w-full overflow-y-auto data-[side=right]:sm:max-w-4xl">{selected && <DetailPanel row={selected} />}</SheetContent>
      </Sheet>
    </div>
  );
}

/* ── the sentence the dealer reads: "local sellers list at $450, clear stock at $430" ────────────────────── */
type Fmt = ReturnType<typeof useFormat>;
function sentence(r: PriceRow, t: (k: string, v?: Record<string, string | number>) => string, fmt: Fmt): string {
  return t(`pr.msg.${r.rec.reason}`, {
    model: `${r.brand} ${r.model}`,
    market: fmt.money(r.market.median, false),
    n: r.market.n,
    our: fmt.money(r.our_price, false),
    suggested: fmt.money(r.rec.suggested_price, false),
    margin: r.rec.est_margin_pct == null ? t("val.na") : fmt.pct(r.rec.est_margin_pct, 1),
    floor: fmt.money(r.rec.floor_price, false),
  });
}

function ActionBadge({ row }: { row: PriceRow }) {
  const { t } = usePresentation();
  const a = row.rec.action;
  return (
    <Badge variant="secondary" className={cn("shrink-0", a === "lower" && "bg-destructive/10 text-destructive", a === "raise" && "bg-success/12 text-success")}>
      {t(`pr.act.${a}`)}
    </Badge>
  );
}

function ConfidenceBadge({ level }: { level: string | undefined }) {
  const { t } = usePresentation();
  const key = level ?? "none";
  return <span className={cn("text-xs", key === "high" ? "text-success" : key === "medium" ? "text-foreground" : "text-muted-foreground")}>{t(`pr.conf.${key}`)}</span>;
}

/* ── table ─────────────────────────────────────────────────────────────────────────────────────────────── */
function ComparisonTable({ rows, onOpen, lang }: { rows: PriceRow[]; onOpen: (r: PriceRow) => void; lang: "en" | "de" }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const columns: Column<PriceRow>[] = [
    {
      key: "model",
      header: t("pr.col.model"),
      sort: (r) => `${r.brand} ${r.model}`,
      cell: (r) => (
        <div>
          <p className="font-medium">{r.model}</p>
          <p className="text-muted-foreground text-xs">{r.brand}</p>
        </div>
      ),
    },
    { key: "our", header: t("pr.col.our"), align: "right", sort: (r) => r.our_price, cell: (r) => fmt.money(r.our_price, false) },
    {
      key: "market",
      header: t("pr.col.market"),
      align: "right",
      sort: (r) => r.market.median,
      cell: (r) =>
        r.market.median ? (
          <div>
            <p>{fmt.money(r.market.median, false)}</p>
            <p className="text-muted-foreground text-xs">
              {t("pr.listings", { n: r.market.n })} · <ConfidenceBadge level={r.market.confidence} />
            </p>
          </div>
        ) : (
          <span className="text-muted-foreground text-xs">{r.last_checked ? t("pr.conf.none") : t("pr.not_checked")}</span>
        ),
    },
    {
      key: "gap",
      header: t("pr.col.gap"),
      align: "right",
      sort: (r) => r.rec.gap_pct,
      cell: (r) => (r.rec.gap_pct == null ? "–" : <span className={cn(r.rec.gap_pct > ABOVE_TOLERANCE_PCT ? "text-destructive" : r.rec.gap_pct < -ABOVE_TOLERANCE_PCT ? "text-success" : "")}>{fmt.pct(r.rec.gap_pct, 1, true)}</span>),
    },
    { key: "units", header: t("pr.col.units"), align: "right", sort: (r) => r.units, cell: (r) => fmt.num(r.units) },
    { key: "days", header: t("pr.col.days"), align: "right", sort: (r) => r.days_in_stock, cell: (r) => (r.days_in_stock == null ? "–" : fmt.num(r.days_in_stock)) },
    { key: "checked", header: t("pr.col.checked"), align: "right", sort: (r) => r.last_checked, cell: (r) => (r.last_checked ? formatDate(r.last_checked, lang) : "–") },
    {
      key: "open",
      header: "",
      cell: (r) => (
        <Button variant="ghost" size="sm" onClick={() => onOpen(r)}>
          {t("pr.detail.open")}
        </Button>
      ),
    },
  ];
  return <DataTable columns={columns} rows={rows} rowKey={(r) => `${r.brand}|${r.model}`} pageSize={10} />;
}

/* ── detail drawer: our price against every verified listing, each linking to its source page ─────────── */
function DetailPanel({ row }: { row: PriceRow }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const query = useDashboardQuery<PricingDetail>("pricing-detail", "/api/pricing/detail", { params: { brand: row.brand, model: row.model } });
  const name = `${row.brand} ${row.model}`;
  return (
    <>
      <SheetHeader>
        <SheetTitle>{t("pr.detail.title", { model: name })}</SheetTitle>
        <SheetDescription>{sentence(row, t, fmt)}</SheetDescription>
      </SheetHeader>
      <div className="space-y-6 px-4 pb-6">
        <QueryBoundary query={query} skeleton={<PanelSkeleton height={240} />}>
          {(d) =>
            d.listings.length === 0 ? (
              <EmptyState title={t("pr.detail.none")} />
            ) : (
              <>
                <section className="space-y-3">
                  <h3 className="text-sm font-medium">{t("pr.detail.dist", { n: d.listings.length })}</h3>
                  <PriceRuler listings={d.listings} market={d.market} ours={row.our_price} suggested={row.rec.suggested_price} fmt={fmt} t={t} />
                  <p className="text-muted-foreground text-xs">
                    {t("pr.detail.median")}: {fmt.money(d.market.median, false)} · {t("pr.detail.range")}: {fmt.money(d.market.min, false)} – {fmt.money(d.market.max, false)}
                  </p>
                </section>
                <section className="space-y-2">
                  <h3 className="text-sm font-medium">{t("pr.detail.listings")}</h3>
                  <p className="text-muted-foreground text-xs">{t("pr.detail.pages")}</p>
                  <div className="rounded-lg border">
                    <table className="w-full table-fixed text-xs">
                      <thead className="bg-muted/50 text-xs">
                        <tr className="text-left">
                          {([["pr.col.source", "w-[15%]"], ["pr.col.trim", "w-[24%]"], ["pr.col.year", "w-[8%]"], ["pr.col.dealer", "w-[22%]"], ["pr.col.location", "w-[18%]"]] as const).map(([k, w]) => (
                            <th key={k} className={`px-2 py-2 font-medium ${w}`}>{t(k)}</th>
                          ))}
                          <th className="w-[13%] px-2 py-2 text-right font-medium">{t("pr.col.price")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.listings.map((l, i) => (
                          <tr key={`${l.url}-${i}`} className="border-t">
                            <td className="px-2 py-2 break-words">
                              <a href={l.url} target="_blank" rel="noopener noreferrer" className="text-primary inline-flex items-center gap-1 underline-offset-4 hover:underline">
                                {sourceName(l.source)}
                                <ExternalLink className="size-3" aria-hidden />
                              </a>
                            </td>
                            <td className="px-2 py-2 break-words">{l.trim ?? "–"}</td>
                            <td className="tabular px-2 py-2">{l.year ?? "–"}</td>
                            <td className="px-2 py-2 break-words">{l.dealer_name ?? "–"}</td>
                            <td className="px-2 py-2 break-words">{l.location ?? "–"}</td>
                            <td className="tabular px-2 py-2 text-right">{fmt.money(l.price, false)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {d.delisted.length > 0 && <p className="text-muted-foreground text-xs">{t("pr.detail.delisted", { n: d.delisted.length })}</p>}
                  {row.last_checked && <p className="text-muted-foreground text-xs">{t("pr.col.checked")}: {formatDate(row.last_checked, lang)}</p>}
                </section>
              </>
            )
          }
        </QueryBoundary>
        <p className="text-muted-foreground text-xs leading-relaxed">{t("pr.disclaimer")}</p>
      </div>
    </>
  );
}

const SOURCE_NAMES: Record<string, string> = { "cars.com": "Cars.com", "autotrader.com": "Autotrader", "cargurus.com": "CarGurus" };
const sourceName = (key: string) => SOURCE_NAMES[key] ?? key;

/** A price line: every competitor listing as a dot, the middle half shaded, the median ticked, and where we sit. */
function PriceRuler({ listings, market, ours, suggested, fmt, t }: { listings: PriceListing[]; market: PricingDetail["market"]; ours: number | null; suggested: number | null; fmt: Fmt; t: (k: string, v?: Record<string, string | number>) => string }) {
  const values = [...listings.map((l) => l.price), ...(ours ? [ours] : []), ...(suggested ? [suggested] : [])];
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = (hi - lo) * 0.06 || 1;
  const from = lo - pad;
  const span = hi + pad - from;
  const at = (v: number) => `${Math.min(100, Math.max(0, ((v - from) / span) * 100))}%`;
  return (
    <div className="px-2 pt-8 pb-8" role="img" aria-label={t("pr.detail.dist", { n: listings.length })}>
      <div className="bg-muted relative h-2 rounded-full">
        {market.p25 != null && market.p75 != null && <div className="bg-primary/25 absolute inset-y-0 rounded-full" style={{ left: at(market.p25), width: `calc(${at(market.p75)} - ${at(market.p25)})` }} />}
        {listings.map((l, i) => (
          <span key={`${l.url}-${i}`} tabIndex={0} className="group absolute top-1/2 z-10 -translate-x-1/2 -translate-y-1/2 hover:z-30 focus:z-30 focus:outline-none" style={{ left: at(l.price) }}>
            <span className="bg-primary/70 group-hover:bg-primary block size-2.5 rounded-full border border-white/60 transition-transform group-hover:scale-150 group-focus:scale-150" />
            <span role="tooltip" className="bg-foreground text-background pointer-events-none absolute bottom-full left-1/2 mb-2 hidden -translate-x-1/2 rounded px-2 py-1 text-[11px] leading-tight whitespace-nowrap shadow-md group-hover:block group-focus:block">
              <span className="block font-medium">{l.dealer_name ?? sourceName(l.source)}</span>
              <span className="tabular block">{fmt.money(l.price, false)}</span>
            </span>
          </span>
        ))}
        {market.median != null && <span className="bg-foreground absolute -inset-y-1.5 w-0.5" style={{ left: at(market.median) }} />}
        {ours != null && (
          <span className="absolute -top-8 -translate-x-1/2 text-center" style={{ left: at(ours) }}>
            <span className="bg-foreground text-background block rounded px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap">{t("pr.detail.you", { price: fmt.money(ours, false) })}</span>
            <span className="bg-foreground mx-auto block h-3 w-0.5" />
          </span>
        )}
        {suggested != null && ours != null && suggested !== ours && (
          <span className="absolute top-4 -translate-x-1/2 text-center" style={{ left: at(suggested) }}>
            <span className="border-success bg-success/10 text-success mx-auto block h-2 w-0.5" />
            <span className="text-success block text-[11px] font-medium whitespace-nowrap">{fmt.money(suggested, false)}</span>
          </span>
        )}
      </div>
    </div>
  );
}
