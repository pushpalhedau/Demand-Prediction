"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { usePresentation } from "@/lib/session";

/** The end of the forecast page: one line and one button to the stock plan, which turns the forecast into orders. */
export function ForecastClosing() {
  const { t } = usePresentation();
  return (
    <section className="bg-card flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-5 shadow-xs" aria-label={t("fc.end.next_title")}>
      <div className="min-w-0 space-y-0.5">
        <p className="text-sm font-medium">{t("fc.end.next_title")}</p>
        <p className="text-muted-foreground max-w-xl text-sm leading-relaxed">{t("fc.end.next_body")}</p>
      </div>
      <Link href="/inventory" className="hover:bg-accent inline-flex items-center gap-1.5 rounded-full border px-4 py-1.5 text-sm font-medium transition-colors">
        {t("fc.champ.to_stock")}
        <ArrowRight className="size-3.5" aria-hidden />
      </Link>
    </section>
  );
}
