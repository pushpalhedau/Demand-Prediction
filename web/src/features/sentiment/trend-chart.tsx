"use client";

import { useMemo } from "react";
import { Bar, CartesianGrid, ComposedChart, Line, ReferenceLine, XAxis, YAxis } from "recharts";
import { valueTip } from "@/components/charts/tooltip";
import { Panel } from "@/components/data/chart-card";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { usePresentation } from "@/lib/session";
import type { Article } from "@/lib/types";
import { dailyTone } from "./signals";

/** How the news has read day by day: average tone as a line, and how many articles there were as bars. */
export function ToneTrend({ articles }: { articles: Article[] }) {
  const { t } = usePresentation();
  const rows = useMemo(() => dailyTone(articles), [articles]);
  const config = {
    tone: { label: t("sa2.trend.tone"), color: "var(--series-curr)" },
    n: { label: t("sa2.trend.volume"), color: "var(--muted-foreground)" },
  } satisfies ChartConfig;
  if (rows.length < 2) return null;
  const span = Math.max(0.2, ...rows.map((r) => Math.abs(r.tone))) * 1.3;

  return (
    <Panel
      card
      title={t("sa2.trend.title")}
    >
      <ChartContainer config={config} className="h-[260px] w-full">
        <ComposedChart data={rows} margin={{ left: 0, right: 8, top: 8 }}>
          <CartesianGrid vertical={false} strokeOpacity={0.6} />
          <XAxis dataKey="x" tickFormatter={(v: string) => v.slice(5)} tickLine={false} axisLine={false} tickMargin={8} minTickGap={20} />
          <YAxis yAxisId="tone" domain={[-span, span]} tickFormatter={(v: number) => v.toFixed(1)} tickLine={false} axisLine={false} width={36} />
          <YAxis yAxisId="n" orientation="right" hide />
          <ReferenceLine yAxisId="tone" y={0} stroke="var(--muted-foreground)" strokeDasharray="3 3" />
          <ChartTooltip
            cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }}
            content={<ChartTooltipContent formatter={valueTip(config, (v, key) => (key === "tone" ? v.toFixed(2) : String(v)))} />}
          />
          <Bar yAxisId="n" dataKey="n" fill="var(--color-n)" fillOpacity={0.18} radius={[2, 2, 0, 0]} />
          <Line yAxisId="tone" dataKey="tone" type="monotone" stroke="var(--color-tone)" strokeWidth={2.25} dot={{ r: 2.5 }} activeDot={{ r: 4 }} />
        </ComposedChart>
      </ChartContainer>
    </Panel>
  );
}
