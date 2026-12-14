"use client";

import { ArrowRight, CalendarCheck, Boxes, Tags, TrendingUp, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useMemo } from "react";
import { Section } from "@/components/data/section";
import { hasTranslation } from "@/lib/i18n";
import { useFormat, useMe, usePresentation } from "@/lib/session";
import type { SentimentOverview } from "@/lib/types";
import { PRICE_THEMES, signalWord, themeDrivers } from "./signals";

interface Card {
  tab: string;
  href: string;
  icon: LucideIcon;
  title: string;
  value: string;
  body: string;
  tone: "positive" | "negative" | "neutral";
}

/** What the news means for each step of the flow, with a link into that page. Only pages this account has are shown. */
export function Impact({ data }: { data: Pick<SentimentOverview, "stats" | "articles" | "monthly_runrate"> }) {
  const { t, lang, tv } = usePresentation();
  const fmt = useFormat();
  const { data: me } = useMe();

  const cards = useMemo<Card[]>(() => {
    const net = data.stats.net_demand_signal_pct;
    const word = signalWord(net);
    const toneOf = (v: number): Card["tone"] => (v > 0.05 ? "positive" : v < -0.05 ? "negative" : "neutral");
    const themeName = (key: string) => (hasTranslation(lang, `sa.theme.${key}`) ? t(`sa.theme.${key}`) : key);
    const units = Math.round((data.monthly_runrate * net) / 100);
    const exposed = Object.entries(data.stats.segment_changes ?? {})
      .filter(([k, v]) => k !== "All" && Math.abs(v) >= 0.05)
      .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    const drivers = themeDrivers(data.articles).filter((d) => Math.abs(d.mean) >= 0.1);
    const priceDriver = drivers.filter((d) => PRICE_THEMES.includes(d.theme)).sort((a, b) => Math.abs(b.mean) - Math.abs(a.mean))[0];

    return [
      {
        tab: "tab.forecasting",
        href: "/forecasting",
        icon: TrendingUp,
        title: t("sa2.imp.forecast"),
        value: word === "flat" ? t("sa2.imp.no_shift") : `${units < 0 ? "−" : "+"}${fmt.num(Math.abs(units), 0)} ${t("sa2.imp.units_month")}`,
        body: t(word === "flat" ? "sa2.imp.forecast_flat" : "sa2.imp.forecast_move"),
        tone: toneOf(net),
      },
      {
        tab: "tab.inventory",
        href: "/inventory",
        icon: Boxes,
        title: t("sa2.imp.inventory"),
        value: exposed[0] ? `${tv(exposed[0][0])} ${fmt.pct(exposed[0][1], 1, true)}` : t("sa2.imp.no_segment"),
        body: exposed.length ? t("sa2.imp.inventory_move", { segs: exposed.slice(0, 2).map(([s]) => tv(s)).join(", ") }) : t("sa2.imp.inventory_flat"),
        tone: exposed[0] ? toneOf(exposed[0][1]) : "neutral",
      },
      {
        tab: "tab.pricing",
        href: "/pricing",
        icon: Tags,
        title: t("sa2.imp.pricing"),
        value: priceDriver ? `${themeName(priceDriver.theme)} ${fmt.pct(priceDriver.mean, 1, true)}` : t("sa2.imp.no_price"),
        body: priceDriver ? t("sa2.imp.pricing_move") : t("sa2.imp.pricing_flat"),
        tone: priceDriver ? toneOf(priceDriver.mean) : "neutral",
      },
      {
        tab: "tab.plan",
        href: "/plan",
        icon: CalendarCheck,
        title: t("sa2.imp.plan"),
        value: t(`sa.word.${word}`),
        body: t(word === "flat" ? "sa2.imp.plan_flat" : "sa2.imp.plan_move"),
        tone: toneOf(net),
      },
    ];
  }, [data, fmt, lang, t, tv]);

  const shown = cards.filter((c) => me?.tabs.includes(c.tab));
  if (!shown.length) return null;
  const color = { positive: "text-success", negative: "text-destructive", neutral: "text-foreground" } as const;

  return (
    <Section title={t("sa2.imp.title")}>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {shown.map((c) => (
          <li key={c.tab} className="bg-card flex flex-col gap-2 rounded-xl border p-4">
            <p className="text-muted-foreground flex items-center gap-2 text-xs font-medium tracking-[0.06em] uppercase">
              <c.icon className="size-3.5" aria-hidden /> {c.title}
            </p>
            <p className={`font-heading tabular text-xl leading-tight font-semibold ${color[c.tone]}`}>{c.value}</p>
            <p className="text-muted-foreground flex-1 text-sm leading-relaxed">{c.body}</p>
            <Link href={c.href} className="text-primary mt-1 inline-flex items-center gap-1 text-sm font-medium hover:underline">
              {t("sa2.imp.open")} <ArrowRight className="size-3.5" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </Section>
  );
}
