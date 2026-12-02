"use client";

import { ArrowRight, Check, Copy, Undo2 } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Button } from "@/components/ui/button";
import { useFilters, type Filters } from "@/lib/filters";
import { createLocalSet } from "@/lib/local-set";
import { useFormat, usePresentation } from "@/lib/session";
import type { Dimension, Measure, WatchCard } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDrivers } from "./queries";

const reviewed = createLocalSet("predictax.comparison.reviewed");
const SIBLING_MIN_PCT = 3; // the franchise read only counts when the other stores are clearly off the group's pace

/** A link into another module that keeps the dashboard's current filters, overridden by `patch`. */
function hrefTo(path: string, filters: Filters, patch: Record<string, string>): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries({ ...filters, ...patch })) if (v) params.set(k, v);
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}

/**
 * The few stores, franchises or segments worth a look, each with its reason in money and the next step: the module that explains
 * it, a note to copy for the manager, and a reviewed mark. Nothing here changes any plan; it points and records.
 */
export function WatchPanel({ measure, dimension, toggle }: { measure: Measure; dimension: Dimension; toggle: ReactNode }) {
  const { t } = usePresentation();
  const query = useDrivers(measure, dimension);
  return (
    <section className="bg-card space-y-4 rounded-2xl border p-5 shadow-xs" aria-label={t("cmp.watch.title")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="font-heading text-[17px] leading-tight font-semibold tracking-[-0.01em]">{t("cmp.watch.title")}</h2>
          <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">{t("cmp.watch.sub")}</p>
        </div>
        {toggle}
      </div>
      <QueryBoundary query={query} skeleton={<PanelSkeleton height={200} />}>
        {(d) => {
          const cards = d.watch ?? [];
          if (d.status !== "ok") return <p className="text-muted-foreground text-sm">{t("cmp.no_prior")}</p>;
          if (cards.length === 0) return <p className="text-muted-foreground text-sm">{t("cmp.watch.none")}</p>;
          return (
            <ul className="space-y-3">
              {cards.map((c) => (
                <Card key={`${c.kind}:${c.name}`} card={c} measure={measure} dimension={dimension} />
              ))}
            </ul>
          );
        }}
      </QueryBoundary>
      <p className="text-muted-foreground text-xs">{t("cmp.watch.local")}</p>
    </section>
  );
}

function Card({ card: c, measure, dimension }: { card: WatchCard; measure: Measure; dimension: Dimension }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const { filters } = useFilters();
  const marks = reviewed.useSet();
  const [copied, setCopied] = useState(false);

  const behind = c.kind === "behind";
  const id = `${measure}:${dimension}:${c.kind}:${c.name}:${Math.round(c.gap)}`;
  const done = marks.has(id);
  const amount = measure === "units" ? fmt.num(Math.abs(c.gap)) : fmt.money(Math.abs(c.gap));
  const vars = { name: c.name, pct: fmt.pct(c.total_pct, 1, true), group: fmt.pct(c.group_pct, 1, true), gap: amount, word: t(measure === "units" ? "cmp.word.units" : "cmp.word.revenue") };

  const sib = c.sibling_dev_pct;
  const sibling =
    dimension === "store" && c.brand && sib != null && Math.abs(sib) >= SIBLING_MIN_PCT
      ? t(`cmp.watch.sib.${c.kind}_${(sib < 0) === behind ? "same" : "other"}`, { brand: c.brand })
      : null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(t(behind ? "cmp.note.behind" : "cmp.note.ahead", vars));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };

  const links: { href: string; label: string }[] =
    dimension === "store"
      ? [
          { href: c.store_id ? `/regional/${encodeURIComponent(c.store_id)}` : hrefTo("/regional", filters, { q: c.name }), label: t("cmp.act.store") },
          ...(c.brand ? [{ href: hrefTo("/inventory", filters, { brand: c.brand }), label: t("cmp.act.stock_brand", { brand: c.brand }) }] : []),
        ]
      : [
          { href: hrefTo("/inventory", filters, dimension === "brand" ? { brand: c.name } : { category: c.name }), label: t("cmp.act.stock") },
          { href: hrefTo("/forecasting", filters, dimension === "brand" ? { brand: c.name } : { category: c.name }), label: t("cmp.act.forecast") },
        ];

  return (
    <li className={cn("flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-start sm:justify-between", done && "opacity-60")}>
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn("inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold", behind ? "bg-destructive/10 text-destructive" : "bg-success/10 text-success")}>
            {t(behind ? "cmp.watch.tag.behind" : "cmp.watch.tag.ahead")}
          </span>
          {done && <span className="text-muted-foreground text-[11px] font-medium">{t("cmp.act.reviewed")}</span>}
        </div>
        <h3 className="text-sm font-semibold">{t(behind ? "cmp.watch.behind.title" : "cmp.watch.ahead.title", vars)}</h3>
        <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">
          {t(behind ? "cmp.watch.behind.detail" : "cmp.watch.ahead.detail", vars)}
          {sibling ? ` ${sibling}` : ""}
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {links.map((l) => (
          <Button key={l.href} asChild variant="outline" size="sm">
            <Link href={l.href}>
              {l.label} <ArrowRight />
            </Link>
          </Button>
        ))}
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
