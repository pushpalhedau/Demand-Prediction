"use client";

import { Panel } from "@/components/data/chart-card";
import { useFormat, usePresentation } from "@/lib/session";
import type { Article, SentimentOverview } from "@/lib/types";
import { toneMix } from "./signals";

type Stats = SentimentOverview["stats"];

/** What the headline number rests on: how the articles split by tone, the week's drift, and the geopolitical risk reading. */
export function Facts({ stats, articles }: { stats: Stats; articles: Article[] }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const mix = toneMix(articles);
  const total = Math.max(1, mix.positive + mix.neutral + mix.negative);
  const share = (n: number) => (n / total) * 100;
  const trend = stats.trend_7d ?? 0;
  const risk = stats.geopolitical_risk ?? 0;
  const riskWord = risk >= 0.6 ? "high" : risk >= 0.3 ? "medium" : "low";

  return (
    <Panel card title={t("sa2.facts.title")}>
      <div className="space-y-5">
        <div className="space-y-2">
          <div className="flex h-2.5 overflow-hidden rounded-full" role="img" aria-label={t("sa2.facts.mix")}>
            <span className="bg-success" style={{ width: `${share(mix.positive)}%` }} />
            <span className="bg-muted-foreground/30" style={{ width: `${share(mix.neutral)}%` }} />
            <span className="bg-destructive" style={{ width: `${share(mix.negative)}%` }} />
          </div>
          <p className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-xs">
            <span><span className="bg-success mr-1.5 inline-block size-2 rounded-full" />{t("sa2.facts.positive", { n: mix.positive })}</span>
            <span><span className="bg-muted-foreground/40 mr-1.5 inline-block size-2 rounded-full" />{t("sa2.facts.neutral", { n: mix.neutral })}</span>
            <span><span className="bg-destructive mr-1.5 inline-block size-2 rounded-full" />{t("sa2.facts.negative", { n: mix.negative })}</span>
          </p>
        </div>
        <dl className="grid grid-cols-2 gap-4 text-sm">
          <div>
            <dt className="text-muted-foreground text-xs">{t("sa2.facts.trend")}</dt>
            <dd className="font-heading tabular text-lg font-semibold">{fmt.pct(trend, 1, true)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground text-xs">{t("sa2.facts.risk")}</dt>
            <dd className="font-heading text-lg font-semibold">{t(`sa2.risk.${riskWord}`)}</dd>
          </div>
        </dl>
      </div>
    </Panel>
  );
}
