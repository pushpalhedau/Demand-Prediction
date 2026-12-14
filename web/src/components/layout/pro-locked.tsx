"use client";

import { Lock } from "lucide-react";
import { ProBadge } from "@/components/layout/pro-badge";
import { usePresentation } from "@/lib/session";

/** Shown in place of a Pro module on an account that is on the Standard plan. */
export function ProLocked({ module }: { module: string }) {
  const { t } = usePresentation();
  return (
    <div className="bg-card mx-auto mt-10 flex max-w-lg flex-col items-center gap-3 rounded-2xl border px-8 py-12 text-center shadow-xs">
      <span className="bg-muted flex size-11 items-center justify-center rounded-full">
        <Lock className="text-muted-foreground size-5" aria-hidden />
      </span>
      <ProBadge />
      <h1 className="font-heading text-xl font-semibold">{t("pro.locked.title", { module })}</h1>
      <p className="text-muted-foreground text-sm leading-relaxed">{t("pro.locked.body")}</p>
    </div>
  );
}
