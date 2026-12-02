"use client";

import { ArrowLeft, ArrowRight, BellOff, Check, ChevronLeft, ChevronRight, Copy, Undo2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PanelSkeleton } from "@/components/data/chart-card";
import { DataTable, type Column } from "@/components/data/data-table";
import { Section } from "@/components/data/section";
import { Button } from "@/components/ui/button";
import { Cta } from "@/features/plan/plan-page";
import { useCustomerDetail } from "@/lib/customers";
import { formatDate } from "@/lib/format";
import { useFormat, usePresentation } from "@/lib/session";
import type { CustomerDetail } from "@/lib/types";
import { cn } from "@/lib/utils";
import { activeMark, contactMarks, reasonSlug, SNOOZE_DAYS } from "./marks";

const customerHref = (id: string) => `/customers/${encodeURIComponent(id)}`;
const storeHref = (id: string) => `/regional/${encodeURIComponent(id)}`;
const HIGH_RISK = 0.62; // the same line the contact list uses for a churn-risk spike

/**
 * One customer on their own page: who they are to the group, why they are on the contact list and what to do about it (with a message
 * ready to copy), their deals and the lease ahead. Only what outreach needs is shown: no income, credit score, age, gender or
 * nationality ever reaches this page.
 */
export function CustomerPage({ id }: { id: string }) {
  const { t } = usePresentation();
  const detail = useCustomerDetail(id);
  if (detail.isPending) {
    return (
      <div className="space-y-6">
        <PanelSkeleton height={190} />
        <PanelSkeleton height={150} />
        <PanelSkeleton height={260} />
      </div>
    );
  }
  if (detail.isError || !detail.data) {
    return (
      <div className="space-y-6">
        <h1 className="font-heading text-2xl font-semibold">{t("cu.notfound")}</h1>
        <Cta href="/customers">{t("cu.back")}</Cta>
      </div>
    );
  }
  return <Content d={detail.data} />;
}

function Content({ d }: { d: CustomerDetail }) {
  const { t, lang } = usePresentation();
  const fmt = useFormat();
  const c = d.customer;
  const rel = d.relationship;
  const why = d.why;
  const slug = why ? reasonSlug(why.reason) : null;
  const marks = contactMarks.useMap();
  const mark = activeMark(marks[c.customer_id]);
  const [copied, setCopied] = useState(false);

  const name = c.name ?? c.customer_id;
  const date = (iso: string | null) => (iso ? formatDate(iso, lang) : t("val.na"));
  const vars = {
    name,
    vehicle: why?.vehicle ?? d.lease?.vehicle ?? "",
    date: d.lease ? date(d.lease.maturity_date) : "",
    days: d.lease?.days ?? 0,
    store: why?.store ?? "",
    months: rel.months_since_last_deal === null ? "" : fmt.num(rel.months_since_last_deal, 0),
    cadence: rel.cadence_months === null ? "" : fmt.num(rel.cadence_months, 0),
    ltv: fmt.money(rel.lifetime_revenue),
    risk: rel.churn_risk === null ? "" : fmt.pct(rel.churn_risk * 100, 0),
    deals: fmt.num(rel.deals),
  };
  const lead = slug ? t(`cu.why.${slug}`, vars) : t("cu.why.none", vars);
  const pos = d.position;
  const where = [c.customer_type, c.city, c.region].filter(Boolean).join(" · ");

  const copy = async () => {
    if (!slug) return;
    try {
      await navigator.clipboard.writeText(t(`cu.msg.${slug}`, vars));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };
  const setMark = (state: "contacted" | "snoozed" | null) => contactMarks.set(c.customer_id, state ? { state, at: new Date().toISOString() } : null);

  const whenText =
    why && slug === "lease" && why.when_days !== null && why.when_days > 0 ? t("cu.act.within", { n: fmt.num(why.when_days) }) : t("cu.act.now");

  const dealColumns: Column<CustomerDetail["deals"][number]>[] = [
    { key: "date", header: t("cu.deal.date"), cell: (r) => date(r.date), sort: (r) => r.date },
    { key: "vehicle", header: t("cu.q.vehicle"), cell: (r) => <span className="font-medium">{r.vehicle}</span>, sort: (r) => r.vehicle },
    { key: "category", header: t("cu.deal.category"), cell: (r) => r.category ?? "–" },
    { key: "financing", header: t("cu.deal.financing"), cell: (r) => r.financing ?? "–" },
    {
      key: "store",
      header: t("cu.q.store"),
      cell: (r) => (r.store_id ? <Link href={storeHref(r.store_id)} className="hover:underline">{r.store}</Link> : (r.store ?? "–")),
    },
    { key: "revenue", header: t("cu.deal.revenue"), align: "right", cell: (r) => (r.revenue === null ? "–" : fmt.money(r.revenue)), sort: (r) => r.revenue },
  ];

  return (
    <div className="space-y-8">
      <header className="bg-card space-y-4 rounded-2xl border p-5 shadow-xs sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button asChild variant="ghost" size="sm" className="-ml-2">
            <Link href="/customers">
              <ArrowLeft /> {t("cu.back")}
            </Link>
          </Button>
          {pos && (pos.prev_id || pos.next_id) && (
            <div className="flex items-center gap-1.5">
              <span className="text-muted-foreground mr-1 hidden text-xs sm:inline">{t("cu.nav.pos", { i: fmt.num(pos.index), n: fmt.num(pos.total) })}</span>
              {pos.prev_id ? (
                <Button asChild variant="outline" size="sm">
                  <Link href={customerHref(pos.prev_id)}>
                    <ChevronLeft /> {t("cu.nav.prev")}
                  </Link>
                </Button>
              ) : (
                <Button variant="outline" size="sm" disabled>
                  <ChevronLeft /> {t("cu.nav.prev")}
                </Button>
              )}
              {pos.next_id ? (
                <Button asChild variant="outline" size="sm">
                  <Link href={customerHref(pos.next_id)}>
                    {t("cu.nav.next")} <ChevronRight />
                  </Link>
                </Button>
              ) : (
                <Button variant="outline" size="sm" disabled>
                  {t("cu.nav.next")} <ChevronRight />
                </Button>
              )}
            </div>
          )}
        </div>

        <div className="space-y-2">
          <p className="text-muted-foreground text-[11px] font-semibold tracking-[0.1em] uppercase">{t("tab.customers")}</p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h1 className="font-heading text-[1.65rem] leading-[1.15] font-semibold tracking-[-0.02em] sm:text-3xl">{name}</h1>
            {c.segment && <span className="bg-muted text-muted-foreground rounded-full px-3 py-1 text-xs font-semibold">{c.segment}</span>}
            {slug && <span className="bg-primary/10 text-primary rounded-full px-3 py-1 text-xs font-semibold">{t(`cu.reason.${slug}`)}</span>}
            {mark && <span className="bg-success/10 text-success rounded-full px-3 py-1 text-xs font-semibold">{t(`cu.mark.${mark.state}`)}</span>}
          </div>
          {where && <p className="text-muted-foreground text-xs">{where}</p>}
        </div>
        <p className="max-w-3xl text-[15px] leading-relaxed">{lead}</p>
      </header>

      <section aria-label={t("cu.act.title")} className="space-y-3">
        <h2 className="font-heading text-lg font-semibold tracking-[-0.01em]">{t("cu.act.title")}</h2>
        {why && slug ? (
          <div className="bg-card space-y-4 rounded-2xl border p-5 shadow-xs">
            <div className="space-y-1">
              <p className="text-sm font-semibold">{t(`cu.play.${slug}`)}</p>
              <p className="text-muted-foreground text-sm">
                {whenText}. {t("cu.act.worth", { money: fmt.money(why.opportunity_amt) })}
              </p>
              {why.vehicle && <p className="text-muted-foreground text-xs">{t("cu.act.vehicle", { vehicle: why.vehicle })}</p>}
              <p className="text-muted-foreground text-xs">{c.email_opt_in === false ? t("cu.email.no") : c.email_opt_in ? t("cu.email.yes") : ""}</p>
            </div>
            <div className="bg-muted/50 rounded-xl border p-4 text-sm leading-relaxed">{t(`cu.msg.${slug}`, vars)}</div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={() => void copy()}>
                <Copy /> {copied ? t("cu.act.copied") : t("cu.act.copy")}
              </Button>
              {mark?.state === "contacted" ? (
                <Button size="sm" variant="ghost" onClick={() => setMark(null)}>
                  <Undo2 /> {t("cu.act.undo")}
                </Button>
              ) : (
                <Button size="sm" variant="secondary" onClick={() => setMark("contacted")}>
                  <Check /> {t("cu.act.contacted")}
                </Button>
              )}
              {mark?.state === "snoozed" ? (
                <Button size="sm" variant="ghost" onClick={() => setMark(null)}>
                  <Undo2 /> {t("cu.act.undo")}
                </Button>
              ) : (
                <Button size="sm" variant="outline" onClick={() => setMark("snoozed")}>
                  <BellOff /> {t("cu.act.snooze", { n: SNOOZE_DAYS })}
                </Button>
              )}
              {why.store_id && (
                <Button asChild size="sm" variant="outline">
                  <Link href={storeHref(why.store_id)}>
                    {t("cu.act.store", { store: why.store ?? "" })} <ArrowRight />
                  </Link>
                </Button>
              )}
            </div>
            <p className="text-muted-foreground text-xs">{t("cu.act.local")}</p>
          </div>
        ) : (
          <p className="text-muted-foreground bg-card rounded-2xl border p-5 text-sm shadow-xs">{t("cu.act.none")}</p>
        )}
      </section>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Kpi label={t("cu.kpi.ltv")} value={fmt.money(rel.lifetime_revenue)} notes={[t(rel.deals === 1 ? "cu.kpi.deals_one" : "cu.kpi.deals", { n: fmt.num(rel.deals) })]} />
        <Kpi
          label={t("cu.kpi.last")}
          value={rel.months_since_last_deal === null ? t("val.na") : t("cu.months", { n: fmt.num(rel.months_since_last_deal, 0) })}
          notes={[rel.last_deal ? t("cu.kpi.last_on", { date: date(rel.last_deal) }) : null]}
        />
        <Kpi
          label={t("cu.kpi.cycle")}
          value={rel.cadence_months === null ? t("val.na") : t("cu.months", { n: fmt.num(rel.cadence_months, 0) })}
          notes={[rel.cadence_months === null ? t("cu.kpi.cycle_none") : t("cu.kpi.cycle_help")]}
        />
        <Kpi
          label={t("cu.kpi.first")}
          value={rel.first_deal ? date(rel.first_deal) : t("val.na")}
          notes={[c.preferred_category || c.preferred_fuel ? t("cu.kpi.prefers", { what: [c.preferred_category, c.preferred_fuel].filter(Boolean).join(" · ") }) : null]}
        />
        <Kpi
          label={t("cu.kpi.risk")}
          value={rel.churn_risk === null ? t("val.na") : fmt.pct(rel.churn_risk * 100, 0)}
          tone={rel.churn_risk === null ? undefined : rel.churn_risk >= HIGH_RISK ? "bad" : "good"}
          bar={rel.churn_risk === null ? undefined : { value: rel.churn_risk, mark: HIGH_RISK }}
          notes={[rel.loyalty === null ? null : t("cu.kpi.loyalty", { n: fmt.num(rel.loyalty, 0) })]}
        />
      </div>

      {d.lease && (
        <div className={cn("flex flex-wrap items-center justify-between gap-3 rounded-2xl border p-5 shadow-xs", d.lease.days <= 120 ? "border-primary/50 bg-primary/5" : "bg-card")}>
          <div className="space-y-1">
            <p className="text-sm font-semibold">{t("cu.lease.title", { vehicle: d.lease.vehicle ?? "" })}</p>
            <p className="text-muted-foreground text-sm">
              {t("cu.lease.ends", { date: date(d.lease.maturity_date) })} {d.lease.days <= 0 ? t("cu.lease.today") : t("cu.lease.in", { n: fmt.num(d.lease.days) })}
            </p>
          </div>
          {d.lease.store_id && (
            <Button asChild size="sm" variant="outline">
              <Link href={storeHref(d.lease.store_id)}>
                {d.lease.store} <ArrowRight />
              </Link>
            </Button>
          )}
        </div>
      )}

      <Section title={t("cu.deals.title")} description={t(d.deals.length === 1 ? "cu.deals.sub_one" : "cu.deals.sub", { n: fmt.num(d.deals.length) })}>
        <DataTable columns={dealColumns} rows={d.deals} rowKey={(r, i) => `${r.date}-${r.vehicle}-${i}`} initialSort={{ key: "date", dir: "desc" }} pageSize={10} />
      </Section>

      <div className="flex flex-wrap gap-3 border-t pt-6">
        <Cta href="/customers">{t("cu.back")}</Cta>
      </div>
    </div>
  );
}

function Kpi({ label, value, notes, tone, bar }: { label: string; value: string; notes: (string | null)[]; tone?: "good" | "bad"; bar?: { value: number; mark: number } }) {
  return (
    <div className="bg-card flex flex-col gap-2 rounded-2xl border p-5 shadow-xs">
      <p className="text-muted-foreground text-[10px] font-medium tracking-[0.1em] uppercase">{label}</p>
      <p className={cn("font-heading tabular text-2xl leading-none font-semibold tracking-[-0.02em]", tone === "good" && "text-success", tone === "bad" && "text-destructive")}>{value}</p>
      {bar && (
        <div className="bg-muted relative mt-1 h-1.5 rounded-full" role="img" aria-label={value}>
          <div className={cn("absolute inset-y-0 left-0 rounded-full", tone === "bad" ? "bg-destructive" : "bg-success")} style={{ width: `${Math.min(100, bar.value * 100)}%` }} />
          <div className="bg-foreground absolute -inset-y-1 w-0.5 rounded-full" style={{ left: `${bar.mark * 100}%` }} />
        </div>
      )}
      <div className="text-muted-foreground space-y-0.5 text-xs">
        {notes.filter((n): n is string => Boolean(n)).map((n) => (
          <p key={n}>{n}</p>
        ))}
      </div>
    </div>
  );
}
