"use client";

import { ArrowRight } from "lucide-react";
import { Panel, PanelSkeleton } from "@/components/data/chart-card";
import { formatDate, formatMonth } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, usePresentation } from "@/lib/session";
import type { RevenueStory as Story } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Where the money came from: the last 12 months against the 12 before, then each cause with what it cost or added. */
export function RevenueStory() {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const query = useDashboardQuery<Story>("cmp-story", "/api/comparison/revenue-story");
  const d = query.data;

  let body;
  if (query.isPending) {
    body = <PanelSkeleton height={260} />;
  } else if (!d || d.status !== "ok" || d.start == null || d.end == null || d.delta == null) {
    body = <p className="text-muted-foreground text-sm">{d?.status === "not_comparable" ? t("plan.story.unfair") : t("plan.story.none")}</p>;
  } else {
    const span = (a?: string, b?: string) => (a && b ? `${formatMonth(a.slice(0, 7), lang)} – ${formatMonth(b.slice(0, 7), lang)}` : "");
    const flat = Math.abs(d.delta_pct ?? 0) < 0.5;
    const up = d.delta >= 0;
    const parts = d.parts ?? [];
    const biggest = Math.max(1, ...parts.map((p) => Math.abs(p.amount)));
    const partial = d.through && d.window_end && d.through > d.window_end;

    body = (
      <div className="space-y-6">
        <div className="grid items-stretch gap-3 md:grid-cols-[1fr_auto_1fr_auto]">
          <Tile label={t("cmp.story.prior")} value={fmt.money(d.start)} period={span(d.prior_start, d.prior_end)} color="var(--series-prev)" />
          <ArrowRight className="text-muted-foreground hidden size-5 self-center md:block" aria-hidden />
          <Tile label={t("cmp.story.current")} value={fmt.money(d.end)} period={span(d.window_start, d.window_end)} color="var(--series-curr)" />
          <div className={cn("flex flex-col justify-center rounded-xl px-5 py-3", flat ? "bg-muted" : up ? "bg-success/10" : "bg-destructive/10")}>
            <p className={cn("font-heading tabular text-2xl leading-tight font-semibold", flat ? "text-foreground" : up ? "text-success" : "text-destructive")}>
              {up ? "+" : "−"}
              {fmt.money(Math.abs(d.delta))}
            </p>
            <p className="text-muted-foreground tabular text-xs">{fmt.pct(d.delta_pct, 1, true)}</p>
          </div>
        </div>

        {partial && d.through && <p className="text-muted-foreground -mt-3 text-xs">{t("cmp.story.partial", { date: formatDate(d.through, lang) })}</p>}

        <ul className="divide-y">
          {parts.map((p) => {
            const gain = p.amount >= 0;
            const sign = gain ? "up" : "down";
            return (
              <li key={p.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-2 py-3 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_7rem]">
                <div className="min-w-0">
                  <p className="text-sm font-medium">{t(`plan.part.${p.key}.${sign}`)}</p>
                  <p className="text-muted-foreground text-xs leading-snug">{t(`plan.part.${p.key}.${sign}_detail`)}</p>
                </div>
                <span className="bg-muted order-3 col-span-2 h-1.5 rounded-full sm:order-none sm:col-span-1" aria-hidden>
                  <span className="block h-full rounded-full" style={{ width: `${(Math.abs(p.amount) / biggest) * 100}%`, background: gain ? "var(--success)" : "var(--destructive)" }} />
                </span>
                <p className={cn("font-heading tabular text-right text-base font-semibold", gain ? "text-success" : "text-destructive")}>
                  {gain ? "+" : "−"}
                  {fmt.money(Math.abs(p.amount))}
                  <span className="text-muted-foreground block text-[11px] font-normal">{fmt.pct((p.amount / d.start!) * 100, 1, true)}</span>
                </p>
              </li>
            );
          })}
        </ul>
        <p className="text-muted-foreground text-xs">{t("plan.story.note")}</p>
      </div>
    );
  }

  return (
    <Panel card title={t("plan.story.title")}>
      {body}
    </Panel>
  );
}

function Tile({ label, value, period, color }: { label: string; value: string; period: string; color: string }) {
  return (
    <div className="bg-muted/40 rounded-xl border-l-4 px-5 py-3" style={{ borderLeftColor: color }}>
      <p className="text-muted-foreground text-xs font-medium">{label}</p>
      <p className="font-heading tabular text-2xl leading-tight font-semibold">{value}</p>
      {period && <p className="text-muted-foreground text-xs">{period}</p>}
    </div>
  );
}
