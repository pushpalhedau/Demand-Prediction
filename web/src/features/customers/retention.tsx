"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, Download, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, XAxis, YAxis } from "recharts";
import { ChartFrame } from "@/components/charts/chart-frame";
import { Panel, PanelSkeleton } from "@/components/data/chart-card";
import { DataTable, type Column } from "@/components/data/data-table";
import { MetricStrip, MetricStripSkeleton } from "@/components/data/metric-strip";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Section } from "@/components/data/section";
import { EmptyState, ErrorState } from "@/components/data/states";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/chart";
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api } from "@/lib/api";
import { useFilters } from "@/lib/filters";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, usePresentation } from "@/lib/session";
import type { CustomerHit, QueuePage, QueueRow, Retention as RetentionData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { activeMark, contactMarks, reasonSlug } from "./marks";

const PAGE_SIZE = 20;
const ALL_STORES = "__all__";
const BAND_COLOR: Record<string, string> = {
  Active: "var(--success)",
  "In cycle: due back": "var(--chart-1)",
  "Going quiet": "var(--warning)",
  "Likely lost": "var(--destructive)",
};
const customerHref = (id: string) => `/customers/${encodeURIComponent(id)}`;

/** Who to contact and why, one step from each customer's own page; where the book stands; the segments. */
export function Retention({ nav }: { nav: ReactNode }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const query = useDashboardQuery<RetentionData>("cu-retention", "/api/customers/retention");
  const [picked, setPicked] = useState<string[]>([]);
  return (
    <QueryBoundary
      query={query}
      skeleton={
        <div className="space-y-8">
          {nav}
          <PanelSkeleton height={110} />
          <MetricStripSkeleton />
          <PanelSkeleton height={420} />
        </div>
      }
    >
      {(d) => {
        if (d.status !== "ok") {
          return (
            <div className="space-y-8">
              {nav}
              <PageHeading eyebrow={t("tab.customers")} headline={t("cu.no_customers")} />
            </div>
          );
        }
        const bands = d.book ?? [];
        const book = bands.filter((b) => b.customers > 0).map((b) => ({ ...b, fill: BAND_COLOR[b.band] ?? "var(--chart-1)" }));
        const dueBack = bands.find((b) => b.band === "In cycle: due back")?.customers ?? 0;
        const bookConfig = { customers: { label: t("cu.buyers"), color: "var(--chart-1)" } } satisfies ChartConfig;
        return (
          <div className="space-y-8">
            {nav}
            <PageHeading eyebrow={t("tab.customers")} headline={t("cu.head", { flagged: fmt.num(d.queue_total), repeat: fmt.pct(d.repeat_rate_pct, 0) })} />
            <CustomerSearch />
            <MetricStrip
              metrics={[
                { label: t("cu.kpi.buyers"), value: fmt.num(d.buyers), note: t("cu.kpi.buyers_help", { n: fmt.num(d.records) }) },
                { label: t("cu.kpi.repeat"), value: fmt.pct(d.repeat_rate_pct, 0), note: t("cu.kpi.repeat_help") },
                { label: t("cu.kpi.share"), value: fmt.pct(d.repeat_share_pct, 0), note: t("cu.kpi.share_help") },
              ]}
            />

            <ContactNow summary={d.queue_summary ?? []} picked={picked} onPick={setPicked} />
            <ActionQueue stores={d.queue_stores ?? []} reasons={d.queue_reasons ?? {}} picked={picked} onPicked={setPicked} />

            {book.length > 0 && (
              <ChartFrame
                headline={t("cu.book.head", { n: fmt.num(dueBack) })}
                description={t("cu.book.caption")}
                csv={{ filename: "customer_book.csv", headers: [t("cu.book.title"), t("cu.buyers"), t("cu.lifetime")], rows: book.map((b) => [b.band, b.customers, b.lifetime_value]) }}
              >
                {(height) => (
                  <ChartContainer config={bookConfig} className="w-full" style={{ height: Math.max(220, height - 90) }}>
                    <BarChart data={book} layout="vertical" margin={{ left: 0, right: 150, top: 4 }}>
                      <CartesianGrid horizontal={false} strokeOpacity={0.6} />
                      <XAxis type="number" tickFormatter={(v: number) => fmt.compact(v)} tickLine={false} axisLine={false} />
                      <YAxis dataKey="band" type="category" tickLine={false} axisLine={false} width={150} />
                      <ChartTooltip
                        cursor={{ fill: "var(--muted)", opacity: 0.5 }}
                        content={({ active, payload }) => {
                          const r = payload?.[0]?.payload as (typeof book)[number] | undefined;
                          if (!active || !r) return null;
                          return (
                            <div className="bg-background grid gap-0.5 rounded-lg border px-3 py-2 text-xs shadow-xl">
                              <p className="text-sm font-medium">{r.band}</p>
                              <p className="text-muted-foreground">{t(`cu.band.${r.band}`)}</p>
                              <p className="tabular">
                                {fmt.num(r.customers)} · {fmt.money(r.lifetime_value)} {t("cu.lifetime")}
                              </p>
                            </div>
                          );
                        }}
                      />
                      <Bar dataKey="customers" radius={3} barSize={22} isAnimationActive={false}>
                        {book.map((b) => (
                          <Cell key={b.band} fill={b.fill} />
                        ))}
                        <LabelList dataKey="customers" position="right" fontSize={12} className="fill-foreground" formatter={(v: unknown) => fmt.compact(Number(v))} />
                      </Bar>
                    </BarChart>
                  </ChartContainer>
                )}
              </ChartFrame>
            )}

            {d.segments && d.segments.length > 0 && (
              <Section title={t("cu.segments.title")} description={t("cu.segments.sub")}>
                <DataTable
                  rows={d.segments}
                  rowKey={(r) => r.segment}
                  columns={[
                    { key: "segment", header: t("cu.seg.segment"), cell: (r) => <span className="font-medium">{r.segment}</span> },
                    { key: "customers", header: t("cu.seg.customers"), align: "right", cell: (r) => fmt.num(r.customers), sort: (r) => r.customers },
                    { key: "share", header: t("cu.seg.share"), align: "right", cell: (r) => fmt.pct(r.share_pct, 1), sort: (r) => r.share_pct },
                    { key: "rev", header: t("cu.seg.revenue"), align: "right", cell: (r) => fmt.money(r.lifetime_revenue), sort: (r) => r.lifetime_revenue },
                    { key: "repeat", header: t("cu.seg.repeat"), align: "right", cell: (r) => fmt.pct(r.repeat_rate_pct, 0), sort: (r) => r.repeat_rate_pct },
                    { key: "lease", header: t("cu.seg.lease"), align: "right", cell: (r) => fmt.pct(r.lease_pct, 0), sort: (r) => r.lease_pct },
                  ] satisfies Column<NonNullable<RetentionData["segments"]>[number]>[]}
                />
              </Section>
            )}
          </div>
        );
      }}
    </QueryBoundary>
  );
}

/** Type a name, open that customer's page. */
function CustomerSearch() {
  const { t } = usePresentation();
  const { apiParams } = useFilters();
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => {
    const id = window.setTimeout(() => setTerm(text.trim()), 250);
    return () => window.clearTimeout(id);
  }, [text]);
  const enabled = term.length >= 2;
  const hits = useQuery<{ hits: CustomerHit[] }>({
    queryKey: ["cu-search", apiParams, term],
    queryFn: () => api<{ hits: CustomerHit[] }>(`/api/customers/search?${new URLSearchParams({ ...apiParams, q: term }).toString()}`),
    enabled,
    staleTime: 60_000,
  });
  const list = enabled ? hits.data?.hits ?? [] : [];

  return (
    <div className="bg-card relative space-y-3 rounded-2xl border px-5 py-3.5 shadow-xs">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="text-sm font-medium">{t("cu.find.label")}</p>
        <div className="relative w-full max-w-sm">
          <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2" aria-hidden />
          <Input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("cu.find.placeholder")} aria-label={t("cu.find.label")} className="bg-background h-9 rounded-full pl-10" />
        </div>
      </div>
      {enabled && (
        <ul className="divide-y rounded-xl border" aria-label={t("cu.find.label")}>
          {hits.isPending ? (
            <li className="text-muted-foreground px-4 py-3 text-sm">{t("cu.find.searching")}</li>
          ) : list.length === 0 ? (
            <li className="text-muted-foreground px-4 py-3 text-sm">{t("cu.find.none", { q: term })}</li>
          ) : (
            list.map((h) => (
              <li key={h.customer_id}>
                <Link href={customerHref(h.customer_id)} className="hover:bg-accent flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-sm transition-colors">
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{h.name}</span>
                    <span className="text-muted-foreground block text-xs">{[h.city, h.segment].filter(Boolean).join(" · ")}</span>
                  </span>
                  <span className="flex items-center gap-3">
                    {h.listed && <Badge variant="secondary" className="font-normal">{t("cu.find.listed")}</Badge>}
                    <ArrowRight className="text-muted-foreground size-4" aria-hidden />
                  </span>
                </Link>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

/** One card per reason to get in touch, with how many customers and what it is worth; a click narrows the list below to them. */
function ContactNow({ summary, picked, onPick }: { summary: NonNullable<RetentionData["queue_summary"]>; picked: string[]; onPick: (reasons: string[]) => void }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  if (summary.length === 0) return null;
  const show = (reason: string) => {
    onPick([reason]);
    window.setTimeout(() => document.getElementById("queue")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  };
  return (
    <section aria-label={t("cu.now.title")} className="space-y-3">
      <div className="space-y-1">
        <h2 className="font-heading text-lg font-semibold tracking-[-0.01em]">{t("cu.now.title")}</h2>
        <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">{t("cu.now.sub")}</p>
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {summary.map((s) => {
          const slug = reasonSlug(s.reason);
          const on = picked.length === 1 && picked[0] === s.reason;
          return (
            <div key={s.reason} className={cn("bg-card flex flex-col gap-3 rounded-2xl border p-5 shadow-xs", on && "border-primary/60")}>
              <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{t(`cu.reason.${slug}`)}</p>
              <p className="flex items-baseline gap-2">
                <span className="font-heading tabular text-3xl leading-none font-semibold">{fmt.num(s.customers)}</span>
                <span className="text-muted-foreground text-sm">{t("cu.now.customers")}</span>
              </p>
              <p className="text-sm font-medium">{t("cu.now.worth", { money: fmt.money(s.opportunity_amt) })}</p>
              <p className="text-muted-foreground text-xs leading-relaxed">
                {t(`cu.card.${slug}`, { days: s.soonest_days ?? 0 })}
              </p>
              <Button size="sm" variant={on ? "secondary" : "default"} className="mt-auto self-start" onClick={() => show(s.reason)}>
                {t("cu.now.show")} <ArrowRight />
              </Button>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ActionQueue({ stores, reasons, picked, onPicked }: { stores: string[]; reasons: Record<string, number>; picked: string[]; onPicked: (reasons: string[]) => void }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const { apiParams } = useFilters();
  const marks = contactMarks.useMap();
  const reasonNames = Object.keys(reasons).sort();
  const [store, setStore] = useState("");
  const [page, setPage] = useState(0);

  const params = new URLSearchParams(apiParams);
  if (store) params.set("store", store);
  picked.forEach((r) => params.append("reason", r));

  const queue = useQuery<QueuePage>({
    queryKey: ["cu-queue", apiParams, store, [...picked].sort(), page],
    queryFn: () => {
      const q = new URLSearchParams(params);
      q.set("page", String(page));
      q.set("page_size", String(PAGE_SIZE));
      return api<QueuePage>(`/api/customers/queue?${q.toString()}`);
    },
    placeholderData: (previous) => previous,
  });

  const pages = Math.max(1, Math.ceil((queue.data?.total ?? 0) / PAGE_SIZE));
  const columns: Column<QueueRow>[] = [
    {
      key: "name",
      header: t("cu.q.customer"),
      cell: (r) => {
        const mark = activeMark(marks[r.customer_id]);
        return (
          <Link href={customerHref(r.customer_id)} className="group block">
            <span className="font-medium group-hover:underline">{r.name}</span>
            {mark && <span className="text-muted-foreground ml-2 text-[11px]">{t(`cu.mark.${mark.state}`)}</span>}
          </Link>
        );
      },
    },
    { key: "reason", header: t("cu.q.reason"), cell: (r) => <Badge variant="secondary" className="font-normal">{t(`cu.reason.${reasonSlug(r.reason)}`)}</Badge> },
    { key: "store", header: t("cu.q.store"), cell: (r) => r.store ?? "–" },
    { key: "when", header: t("cu.q.contact"), cell: (r) => (r.when_days === null || r.when_days <= 0 ? t("cu.now") : t("cu.in_days", { n: fmt.num(r.when_days) })) },
    { key: "gross", header: t("cu.q.gross"), align: "right", cell: (r) => fmt.money(r.opportunity_amt, false) },
    {
      key: "open",
      header: "",
      align: "right",
      cell: (r) => (
        <Button asChild variant="outline" size="sm" className="whitespace-nowrap">
          <Link href={customerHref(r.customer_id)} aria-label={`${t("cu.open")}: ${r.name}`}>
            {t("cu.open")} <ArrowRight />
          </Link>
        </Button>
      ),
    },
  ];

  const toggle = (reason: string, on: boolean) => {
    onPicked(on ? [...picked, reason] : picked.filter((r) => r !== reason));
    setPage(0);
  };

  return (
    <div id="queue" className="scroll-mt-20">
      <Panel
        title={t("cu.queue.title")}
        description={t("cu.queue.caption")}
        action={
          <Button asChild variant="outline" size="sm">
            <a href={`/api/customers/queue.csv?${params.toString()}`} download>
              <Download /> {t("app.export_csv")}
            </a>
          </Button>
        }
      >
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Select value={store || ALL_STORES} onValueChange={(v) => { setStore(v === ALL_STORES ? "" : v); setPage(0); }}>
            <SelectTrigger size="sm" className="w-64" aria-label={t("cu.q.store")}><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_STORES}>{t("cu.all_stores")}</SelectItem>
              {stores.map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}
            </SelectContent>
          </Select>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm" className="gap-2">
                {t("cu.q.reason")} <Badge variant="secondary">{picked.length === 0 ? t("cu.q.all") : `${picked.length}/${reasonNames.length}`}</Badge> <ChevronDown className="size-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-72">
              <DropdownMenuLabel>{t("cu.q.reason")}</DropdownMenuLabel>
              <DropdownMenuSeparator />
              {reasonNames.map((r) => (
                <DropdownMenuCheckboxItem key={r} checked={picked.includes(r)} onSelect={(e) => e.preventDefault()} onCheckedChange={(on) => toggle(r, on === true)}>
                  {t(`cu.reason.${reasonSlug(r)}`)} <span className="text-muted-foreground ml-auto pl-3 text-xs tabular">{fmt.num(reasons[r])}</span>
                </DropdownMenuCheckboxItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          {picked.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => { onPicked([]); setPage(0); }}>
              {t("cu.q.clear")}
            </Button>
          )}
          <p className="text-muted-foreground ml-auto text-sm tabular">{t("cu.queue.count", { n: fmt.num(queue.data?.total ?? 0) })}</p>
        </div>

        {queue.isError ? (
          <ErrorState message={queue.error.message} />
        ) : queue.data && queue.data.rows.length > 0 ? (
          <>
            <DataTable columns={columns} rows={queue.data.rows} rowKey={(r) => r.customer_id} />
            <div className="mt-4 flex items-center justify-between">
              <p className="text-muted-foreground text-sm tabular">{t("cu.page", { page: page + 1, pages })}</p>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => Math.max(0, p - 1))}>{t("cu.prev")}</Button>
                <Button variant="outline" size="sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>{t("cu.next")}</Button>
              </div>
            </div>
          </>
        ) : queue.isPending ? (
          <PanelSkeleton height={360} />
        ) : (
          <EmptyState title={t("cu.queue.none")} />
        )}
      </Panel>
    </div>
  );
}
