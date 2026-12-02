"use client";

import { Panel, PanelSkeleton } from "@/components/data/chart-card";
import { formatMonth } from "@/lib/format";
import { useDashboardQuery } from "@/lib/query";
import { useFormat, usePresentation } from "@/lib/session";
import type { RevenueStory as Story } from "@/lib/types";

/** Where the money came from: revenue against the year before, split into parts that add up to the change. */
export function RevenueStory() {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const query = useDashboardQuery<Story>("cmp-story", "/api/comparison/revenue-story");
  const d = query.data;

  let body;
  if (query.isPending) {
    body = <PanelSkeleton height={170} />;
  } else if (!d || d.status !== "ok" || d.end == null || d.delta == null) {
    body = <p className="text-muted-foreground text-sm">{d?.status === "not_comparable" ? t("plan.story.unfair") : t("plan.story.none")}</p>;
  } else {
    const month = formatMonth((d.window_end ?? "").slice(0, 7), lang);
    const delta = d.delta;
    const flat = Math.abs(d.delta_pct ?? 0) < 0.5;
    const vars = { month, end: fmt.money(d.end), delta: fmt.money(Math.abs(delta)), pct: fmt.pct(d.delta_pct, 1, true) };
    const headline = flat ? t("plan.story.flat", { month, end: fmt.money(d.end) }) : delta > 0 ? t("plan.story.up", vars) : t("plan.story.down", vars);
    const parts = d.parts ?? [];
    const biggest = Math.max(1, ...parts.map((p) => Math.abs(p.amount)));
    body = (
      <div className="space-y-4">
        <p className="text-[15px] leading-snug font-medium">{headline}</p>
        <ul className="space-y-3">
          {parts.map((p) => {
            const up = p.amount >= 0;
            const sign = up ? "up" : "down";
            return (
              <li key={p.key} className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-start gap-x-4">
                <span className={`font-heading tabular text-lg leading-tight font-semibold ${up ? "text-success" : "text-destructive"}`}>
                  {up ? "+" : "−"}{fmt.money(Math.abs(p.amount))}
                </span>
                <span className="min-w-0 space-y-1">
                  <span className="block text-sm font-medium">{t(`plan.part.${p.key}.${sign}`)}</span>
                  <span className="text-muted-foreground block text-xs leading-relaxed">{t(`plan.part.${p.key}.${sign}_detail`)}</span>
                  <span className="bg-muted block h-1 rounded-full" aria-hidden>
                    <span className="block h-full rounded-full" style={{ width: `${(Math.abs(p.amount) / biggest) * 100}%`, background: up ? "var(--success)" : "var(--destructive)" }} />
                  </span>
                </span>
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
