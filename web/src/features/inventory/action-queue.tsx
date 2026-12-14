"use client";

import { ArrowRightLeft, Check, CirclePause, Copy, Download, PackageMinus, ShoppingCart, Undo2, X } from "lucide-react";
import { useState } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { QueryBoundary } from "@/components/data/query-boundary";
import { Button } from "@/components/ui/button";
import { downloadCsv } from "@/lib/csv";
import { useFormat, usePresentation } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { StockAction, StockPlan } from "@/lib/types";
import { resetApproved, setDecision, useDecisions, useStockPlan, type Decision } from "./decisions";

const TOP = 6;

type Translate = ReturnType<typeof usePresentation>["t"];
type Formatter = ReturnType<typeof useFormat>;

const KIND = {
  order: { icon: ShoppingCart, tone: "bg-primary/10 text-primary" },
  transfer: { icon: ArrowRightLeft, tone: "bg-warning/15 text-warning" },
  defer: { icon: CirclePause, tone: "bg-muted text-muted-foreground" },
  clear: { icon: PackageMinus, tone: "bg-destructive/10 text-destructive" },
} as const;

/**
 * One sentence setting a stock decision beside the local market price of its model (US accounts with stored market data): where
 * you sit against nearby dealers and, when stock should move, the price that clears it within the margin floor. Empty when there is
 * no usable read, so a card never claims more than the data supports.
 */
function marketLine(a: StockAction, t: Translate, fmt: Formatter): string {
  const m = a.market;
  if (!m || !m.median || !m.our_price || m.confidence === "none" || m.reason === "not_comparable" || a.kind === "transfer") return "";
  const gap = m.gap_pct ?? 0;
  const common = { median: fmt.money(m.median, false), our: fmt.money(m.our_price, false), gap: fmt.pct(Math.abs(gap), 0), suggested: fmt.money(m.suggested_price, false) };
  if (a.kind === "order") return gap < -3 ? t("ia.mkt.order_room", common) : "";
  if (gap > 2 && m.action === "lower" && m.suggested_price) return t("ia.mkt.above", common);
  if (gap < -3) return t("ia.mkt.below", common);
  return t("ia.mkt.inline", common);
}

/** The sentences for one action, from its own figures, and the plain message a dealer can paste into an email or chat. */
function describe(a: StockAction, t: Translate, fmt: Formatter): { title: string; detail: string; message: string; note: string } {
  const qty = fmt.num(a.qty);
  switch (a.kind) {
    case "order": {
      const split = a.stores.map((s) => `${s.dealer} ${fmt.num(s.qty)}`).join(", ");
      const n = a.stores.length;
      const money = a.gross_at_risk > 0 ? t("ia.order.risk", { gross: fmt.money(a.gross_at_risk), capital: fmt.money(a.capital_needed) }) : t("ia.order.cost", { capital: fmt.money(a.capital_needed) });
      const body = t("ia.order.detail", {
        on_hand: fmt.num(a.on_hand), inbound: fmt.num(a.inbound), demand: fmt.num(a.monthly_demand), lead: fmt.num(a.lead_days),
        stores: fmt.num(n), stores_word: t(n === 1 ? "inv.word.store" : "inv.word.stores"),
      });
      const mkt = marketLine(a, t, fmt);
      return { title: t("ia.order.title", { qty, vehicle: a.vehicle }), detail: `${body} ${money}${mkt ? ` ${mkt}` : ""}`, message: t("ia.msg.order", { qty, vehicle: a.vehicle, split }), note: split };
    }
    case "transfer": {
      const common = { to: a.to_dealer ?? "", to_on: fmt.num(a.to_on_hand), to_demand: fmt.num(a.to_monthly_demand), to_days: fmt.num(a.to_days_supply), from: a.from_dealer ?? "", from_on: fmt.num(a.from_on_hand) };
      const body = a.from_days_supply == null
        ? t("ia.transfer.detail_idle", common)
        : t("ia.transfer.detail", { ...common, from_demand: fmt.num(a.from_monthly_demand), from_days: fmt.num(a.from_days_supply) });
      const money = t("ia.transfer.money", { gross: fmt.money(a.gross_protected) });
      return {
        title: t("ia.transfer.title", { qty, vehicle: a.vehicle, from: a.from_dealer ?? "", to: a.to_dealer ?? "" }),
        detail: `${body} ${money}`,
        message: t("ia.msg.transfer", { qty, vehicle: a.vehicle, from: a.from_dealer ?? "", to: a.to_dealer ?? "" }),
        note: money,
      };
    }
    case "defer": {
      const days = a.monthly_demand > 0 ? Math.round((a.on_hand / a.monthly_demand) * 30) : 0;
      const detail = a.not_selling
        ? t("ia.defer.detail_idle", { on_hand: fmt.num(a.on_hand), capital: fmt.money(a.capital_avoided) })
        : t("ia.defer.detail", { on_hand: fmt.num(a.on_hand), days: fmt.num(days), capital: fmt.money(a.capital_avoided) });
      const mkt = marketLine(a, t, fmt);
      return {
        title: t("ia.defer.title", { qty, vehicle: a.vehicle }),
        detail: mkt ? `${detail} ${mkt}` : detail,
        message: a.not_selling ? t("ia.msg.defer_idle", { qty, vehicle: a.vehicle }) : t("ia.msg.defer", { qty, vehicle: a.vehicle, days: fmt.num(days) }),
        note: fmt.money(a.capital_avoided),
      };
    }
    case "clear": {
      const body = a.not_selling
        ? t("ia.clear.detail_idle", { qty, capital: fmt.money(a.capital_tied), carry: fmt.money(a.carry_per_month) })
        : t("ia.clear.detail", { on_hand: fmt.num(a.on_hand), demand: fmt.num(a.monthly_demand), qty, capital: fmt.money(a.capital_tied), carry: fmt.money(a.carry_per_month) });
      const aged = a.aged_units > 0 ? ` ${t("ia.clear.aged", { aged: fmt.num(a.aged_units), on_hand: fmt.num(a.on_hand) })}` : "";
      const mkt = marketLine(a, t, fmt);
      return {
        title: t("ia.clear.title", { qty, vehicle: a.vehicle }),
        detail: `${body}${aged}${mkt ? ` ${mkt}` : ""}`,
        message: t("ia.msg.clear", { qty, vehicle: a.vehicle, capital: fmt.money(a.capital_tied) }),
        note: fmt.money(a.capital_tied),
      };
    }
  }
}

/**
 * The inventory page's lead block: the stock plan as decisions a dealer can take. Each card is one action with its reason and
 * money; the dealer approves or skips it and takes the hand-off away (an order sheet by store, or a message to paste). Approving
 * recalculates the plan as if the action were carried out, so the cards and the tables below always agree. The app places nothing
 * itself, and choices live in this browser only.
 */
export function ActionQueue() {
  const { query } = useStockPlan();
  return (
    <QueryBoundary query={query} skeleton={<PanelSkeleton height={260} />}>
      {(d) => (d.status === "ok" ? <Queue plan={d} /> : null)}
    </QueryBoundary>
  );
}

function Queue({ plan }: { plan: StockPlan }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const open = plan.actions ?? [];
  const done = plan.committed ?? [];
  const s = plan.actions_summary;
  const before = plan.before;
  const decisions = useDecisions();
  const [all, setAll] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);

  const copy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(id);
      window.setTimeout(() => setCopied((c) => (c === id ? null : c)), 1600);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };

  const skipped = open.filter((a) => decisions[a.id] === "skipped").length;
  const total = open.length + done.length;
  const shown = all ? open : open.slice(0, TOP);

  const exportApproved = () =>
    downloadCsv(
      "approved_stock_actions.csv",
      [t("ia.col.action"), t("sp.col.vehicle"), t("ia.col.from"), t("ia.col.to"), t("ia.col.qty"), t("ia.col.note")],
      done.map((a) => [
        t(`ia.kind.${a.kind}`),
        a.vehicle,
        a.kind === "transfer" ? a.from_dealer : "",
        a.kind === "transfer" ? a.to_dealer : "",
        a.qty,
        describe(a, t, fmt).note,
      ]),
    );

  const numbers: { label: string; show: boolean }[] = s
    ? [
        { label: t("ia.sum.risk", { v: fmt.money(s.gross_at_risk) }), show: s.gross_at_risk > 0 },
        { label: t("ia.sum.moves", { v: fmt.money(s.gross_protected_by_moves) }), show: s.gross_protected_by_moves > 0 },
        { label: t("ia.sum.free", { v: fmt.money(s.capital_free) }), show: s.capital_free > 0 },
        { label: t("ia.sum.carry", { v: fmt.money(s.carry_per_month) }), show: s.carry_per_month > 0 },
      ]
    : [];

  const card = (a: StockAction, decision: Decision | undefined) => (
    <Card key={a.id} action={a} decision={decision} copied={copied === a.id} onDecide={(v) => setDecision(a.id, v)} onCopy={(text) => void copy(a.id, text)} />
  );

  return (
    <section className="bg-card space-y-4 rounded-2xl border p-5 shadow-xs" aria-label={t("ia.title")}>
      <div className="space-y-1">
        <h2 className="font-heading text-[17px] leading-tight font-semibold tracking-[-0.01em]">{t("ia.title")}</h2>
      </div>

      {total === 0 ? (
        <p className="text-muted-foreground text-sm">{t("ia.empty")}</p>
      ) : (
        <>
          {before && s && done.length > 0 && (
            <div className="border-success/40 bg-success/5 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3">
              <p className="text-sm">
                {t("ia.after", {
                  n: done.length,
                  risk_from: fmt.money(before.actions_summary.gross_at_risk),
                  risk_to: fmt.money(s.gross_at_risk),
                  free_from: fmt.money(before.actions_summary.capital_free),
                  free_to: fmt.money(s.capital_free),
                })}
              </p>
              <Button variant="ghost" size="sm" onClick={resetApproved}>
                <Undo2 /> {t("ia.reset")}
              </Button>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
            {numbers.filter((n) => n.show).map((n) => (
              <p key={n.label} className="text-sm font-medium">{n.label}</p>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-muted-foreground text-xs">
              {s ? t("ia.counts", { order: s.order, transfer: s.transfer, defer: s.defer, clear: s.clear }) : null}
              {" · "}
              {t("ia.progress", { done: done.length + skipped, total })}
            </p>
            <Button variant="outline" size="sm" disabled={done.length === 0} onClick={exportApproved}>
              <Download /> {t("ia.export", { n: done.length })}
            </Button>
          </div>

          {open.length === 0 ? (
            <p className="text-muted-foreground text-sm">{t("ia.all_done")}</p>
          ) : (
            <ul className="space-y-3">{shown.map((a) => card(a, decisions[a.id]))}</ul>
          )}

          {done.length > 0 && (
            <div className="space-y-2 border-t pt-4">
              <h3 className="text-sm font-semibold">{t("ia.approved_group", { n: done.length })}</h3>
              <p className="text-muted-foreground text-xs">{t("ia.approved_note")}</p>
              <ul className="space-y-3">{done.map((a) => card(a, "approved"))}</ul>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-muted-foreground text-xs">{t("ia.saved")}</p>
            {open.length > TOP && (
              <Button variant="outline" size="sm" onClick={() => setAll((v) => !v)}>
                {all ? t("sp.show_top", { n: TOP }) : t("sp.show_all", { n: open.length })}
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

function Card({ action, decision, copied, onDecide, onCopy }: { action: StockAction; decision?: Decision; copied: boolean; onDecide: (v: Decision | null) => void; onCopy: (text: string) => void }) {
  const { t } = usePresentation();
  const fmt = useFormat();
  const text = describe(action, t, fmt);
  const { icon: Icon, tone } = KIND[action.kind];
  const sheet = () =>
    action.kind === "order" &&
    downloadCsv(
      `order_${action.vehicle.replace(/[^A-Za-z0-9]+/g, "_")}.csv`,
      [t("ia.col.store"), t("sp.col.vehicle"), t("ia.col.qty"), t("sp.col.capital")],
      action.stores.map((s) => [s.dealer, action.vehicle, s.qty, s.capital_needed]),
    );
  const urgent: string | null = action.urgent && action.kind === "order" ? t("ia.urgent.order") : action.urgent && action.kind === "transfer" ? t("ia.urgent.transfer") : null;

  return (
    <li className={cn("flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-start sm:justify-between", decision === "approved" && "border-success/50 bg-success/5", decision === "skipped" && "opacity-60")}>
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold", tone)}>
            <Icon className="size-3.5" aria-hidden /> {t(`ia.kind.${action.kind}`)}
          </span>
          {urgent && <span className="text-destructive text-[11px] font-medium">{urgent}</span>}
          {decision && <span className="text-muted-foreground text-[11px] font-medium">{t(`ia.status.${decision}`)}</span>}
        </div>
        <h3 className="text-sm font-semibold">{text.title}</h3>
        <p className="text-muted-foreground max-w-3xl text-sm leading-relaxed">{text.detail}</p>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {decision ? (
          <Button variant="ghost" size="sm" onClick={() => onDecide(null)}>
            <Undo2 /> {t("ia.btn.undo")}
          </Button>
        ) : (
          <>
            <Button size="sm" onClick={() => onDecide("approved")}>
              <Check /> {t("ia.btn.approve")}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => onDecide("skipped")}>
              <X /> {t("ia.btn.skip")}
            </Button>
          </>
        )}
        {action.kind === "order" ? (
          <Button variant="outline" size="sm" onClick={sheet}>
            <Download /> {t("ia.btn.sheet")}
          </Button>
        ) : null}
        <Button variant="outline" size="sm" onClick={() => onCopy(text.message)}>
          <Copy /> {copied ? t("ia.btn.copied") : t("ia.btn.copy")}
        </Button>
      </div>
    </li>
  );
}
