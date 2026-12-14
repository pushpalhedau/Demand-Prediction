"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RefreshCw } from "lucide-react";
import { useState } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { PageHeading } from "@/components/data/page-heading";
import { QueryBoundary } from "@/components/data/query-boundary";
import { RichText } from "@/components/data/rich-text";
import { ErrorState } from "@/components/data/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api } from "@/lib/api";
import { useFormat, usePresentation } from "@/lib/session";
import type { PipelineStatus, SentimentOverview } from "@/lib/types";
import { DemandWatch } from "./demand-watch";
import { Facts } from "./facts";
import { Impact } from "./impact";
import { ToneTrend } from "./trend-chart";
import { BottomLine, Headline } from "./headline";
import { signalWord } from "./signals";

export function SentimentPage() {
  const { t } = usePresentation();
  const fmt = useFormat();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["sentiment"], queryFn: () => api<SentimentOverview>("/api/sentiment/overview"), staleTime: 5 * 60_000 });
  const [timespan, setTimespan] = useState("30d");
  const [status, setStatus] = useState<PipelineStatus | null>(null);

  const refresh = useMutation({
    mutationFn: () => api<PipelineStatus>("/api/sentiment/refresh", { method: "POST", body: { timespan } }),
    onSuccess: async (result) => {
      setStatus(result);
      await queryClient.invalidateQueries({ queryKey: ["sentiment"] });
    },
  });

  const data = query.data;
  const hasSignals = Boolean(data && data.stats.total_articles > 0 && data.articles.length > 0);
  const headline = data && hasSignals
    ? t(`sa.head.${signalWord(data.stats.net_demand_signal_pct)}`, { pct: fmt.pct(data.stats.net_demand_signal_pct, 1, true) })
    : t("sa.head.empty");

  const controls = (
    <>
      <Select value={timespan} onValueChange={setTimespan}>
        <SelectTrigger size="sm" className="w-40" aria-label={t("sa.window")}><SelectValue /></SelectTrigger>
        <SelectContent>
          {Object.entries(data?.timespans ?? { "Last 30 days": "30d" }).map(([label, value]) => (
            <SelectItem key={value} value={value}>{label}</SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
        {refresh.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} {t("sa.refresh")}
      </Button>
    </>
  );

  return (
    <div className="space-y-8">
      <PageHeading eyebrow={t("sa.title")} headline={headline} actions={controls} />
      {refresh.isPending && <p className="text-muted-foreground text-sm">{t("sa.fetching")}</p>}
      {refresh.isError && <ErrorState message={refresh.error.message} />}
      {status && <PipelineNotice status={status} />}

      <QueryBoundary query={query} skeleton={<PanelSkeleton height={420} />}>
        {(d) =>
          d.stats.total_articles === 0 || d.articles.length === 0 ? (
            <p className="text-muted-foreground max-w-xl text-sm leading-relaxed">
              <RichText text={t("sa.empty")} />
            </p>
          ) : (
            <div className="space-y-8">
              <StatusStrip stats={d.stats} articles={d.articles} />
              <div className="grid gap-5 lg:grid-cols-[3fr_2fr]">
                <Headline stats={d.stats} runrate={d.monthly_runrate} />
                <Facts stats={d.stats} articles={d.articles} />
              </div>
              <BottomLine stats={d.stats} articles={d.articles} runrate={d.monthly_runrate} />
              <Impact data={d} />
              <ToneTrend articles={d.articles} />
              <DemandWatch stats={d.stats} articles={d.articles} />
            </div>
          )
        }
      </QueryBoundary>
    </div>
  );
}

/** How fresh the read is, and whether the scoring is real or illustrative. */
function StatusStrip({ stats, articles }: { stats: SentimentOverview["stats"]; articles: SentimentOverview["articles"] }) {
  const { t } = usePresentation();
  const dates = articles.map((a) => a.published_date).filter(Boolean).sort() as string[];
  const mock = stats.mode === "mock";
  return (
    <div className="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
      <span>{t("sa2.status.articles", { n: articles.length })}</span>
      {dates.length > 0 && <span>{t("sa2.status.range", { from: dates[0]!, to: dates[dates.length - 1]! })}</span>}
      {stats.last_updated && <span>{t("sa2.status.updated", { date: stats.last_updated })}</span>}
      {mock && <span className="bg-warning/15 text-foreground rounded-full px-2 py-0.5 font-medium">{t("sa2.status.mock")}</span>}
    </div>
  );
}

function PipelineNotice({ status }: { status: PipelineStatus }) {
  const { t } = usePresentation();
  const errors = status.errors ?? [];
  // A fallback to the secondary news source is expected behaviour, not a failure.
  const notes = errors.filter((e) => e.includes("Google News RSS"));
  const hard = errors.filter((e) => !e.includes("Google News RSS"));
  const summary = t("sa.status.summary", {
    fetched: status.fetch?.fetched_from_gdelt ?? 0,
    source: status.fetch?.source ?? "news",
    added: status.fetch?.inserted ?? 0,
    scored: status.analyze?.articles_found ?? 0,
    mode: (status.mode ?? "").toUpperCase(),
  });
  return (
    <Alert variant={hard.length ? "destructive" : "default"}>
      <AlertTitle>{hard.length ? t("sa.status.warn", { msg: hard.join("; ") }) : t("sa.status.done")}</AlertTitle>
      <AlertDescription>
        {summary}
        {notes.map((n) => (
          <span key={n} className="mt-1 block">{n}</span>
        ))}
      </AlertDescription>
    </Alert>
  );
}
