"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { hasTranslation } from "@/lib/i18n";
import { useFormat, usePresentation } from "@/lib/session";
import type { SentimentPulse } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useMarketPulse } from "./queries";
import { PRICE_THEMES, signalWord, themeDrivers } from "./signals";

const TONE = { tailwind: "var(--success)", headwind: "var(--destructive)", flat: "var(--muted-foreground)" } as const;

export type PulseContext = "plan" | "overview" | "forecast" | "inventory" | "pricing";

/**
 * One line of market context for a page in the decision flow: what the news says about demand, and what that means
 * for the work on this page. Hidden when the account has no Market Sentiment, or no news has been scored yet.
 */
export function MarketPulse({ context, className }: { context: PulseContext; className?: string }) {
  const { data } = useMarketPulse();
  if (!data || data.stats.total_articles === 0 || data.articles.length === 0) return null;
  return <PulseStrip data={data} context={context} className={className} />;
}

function PulseStrip({ data, context, className }: { data: SentimentPulse; context: PulseContext; className?: string }) {
  const { t, lang, tv } = usePresentation();
  const fmt = useFormat();
  const net = data.stats.net_demand_signal_pct;
  const word = signalWord(net);
  const color = TONE[word];
  const themeName = (key: string) => (hasTranslation(lang, `sa.theme.${key}`) ? t(`sa.theme.${key}`) : key);
  const units = Math.round((data.monthly_runrate * net) / 100);

  const exposed = Object.entries(data.stats.segment_changes ?? {})
    .filter(([k, v]) => k !== "All" && Math.abs(v) >= 0.05)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
    .slice(0, 2);
  const drivers = themeDrivers(data.articles).filter((d) => Math.abs(d.mean) >= 0.1).sort((a, b) => Math.abs(b.mean) - Math.abs(a.mean));
  const priceDriver = drivers.find((d) => PRICE_THEMES.includes(d.theme));

  let line: string;
  if (word === "flat") line = t("mp.flat");
  else if (context === "inventory" && exposed.length) line = t("mp.exposed", { segs: exposed.map(([s, v]) => `${tv(s)} (${fmt.pct(v, 1, true)})`).join(", ") });
  else if (context === "pricing") line = priceDriver ? t("mp.price", { theme: themeName(priceDriver.theme), pct: fmt.pct(priceDriver.mean, 1, true) }) : t("mp.price_none");
  else line = t(net < 0 ? "mp.units_down" : "mp.units_up", { v: fmt.num(Math.abs(units), 0) });
  const hint = context === "forecast" && word !== "flat" ? ` ${t("mp.forecast_hint")}` : "";

  return (
    <aside className={cn("bg-card flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border px-4 py-3 text-sm", className)} aria-label={t("mp.title")}>
      <span className="flex items-center gap-2 font-medium">
        <span aria-hidden className="size-2.5 rounded-full" style={{ background: color }} />
        {t("mp.title")}: <span style={{ color }}>{t(`sa.word.${word}`)}</span>
        <span className="tabular text-muted-foreground font-normal">{fmt.pct(net, 1, true)}</span>
      </span>
      <span className="text-muted-foreground min-w-[14rem] flex-1">
        {line}
        {hint}
      </span>
      {data.stats.mode === "mock" && <span className="text-muted-foreground rounded-full border px-2 py-0.5 text-[11px]">{t("mp.mock")}</span>}
      <Link href="/sentiment" className="hover:bg-accent inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-medium transition-colors">
        {t("mp.open")} <ArrowRight className="size-3" aria-hidden />
      </Link>
    </aside>
  );
}
