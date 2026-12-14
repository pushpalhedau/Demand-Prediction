import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";
import type { SentimentPulse } from "@/lib/types";

/** The market read for other pages. Only runs for an account that has Market Sentiment, and never fetches or scores news. */
export function useMarketPulse() {
  const { data: me } = useMe();
  const enabled = Boolean(me && me.tabs.includes("tab.sentiment") && me.organisation.plan === "pro");
  return useQuery({ queryKey: ["sentiment-pulse"], queryFn: () => api<SentimentPulse>("/api/sentiment/pulse"), staleTime: 5 * 60_000, enabled });
}
