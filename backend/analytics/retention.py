"""
Retention analytics over the customer book: who to contact now, where the book stands, and how the segments differ.

Presentation-free (labels are stable keys, never display text), so any frontend can render them.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from backend.analytics.benchmarks import gross_series

SEGMENT_ORDER = ["High-Value / Prime", "Loyal Repeat", "Core Mainstream", "Value Buyers", "Lapsed / At-Risk"]

# Highest priority first: a customer gets only the most actionable reason that applies.
REASON_PRIORITY = ["Lease maturing", "Overdue for next vehicle", "Lapsed high-value", "Churn-risk spike"]
REASON_PLAY = {
    "Lease maturing": "Lease pull-ahead offer",
    "Overdue for next vehicle": "Trade-cycle call",
    "Lapsed high-value": "GM win-back call",
    "Churn-risk spike": "Retention save call",
}

# Where a buyer sits in the ownership cycle, by months since their last deal (or an active lease).
BOOK_BANDS = [
    ("Active", 0, 24),
    ("In cycle: due back", 24, 48),
    ("Going quiet", 48, 84),
    ("Likely lost", 84, 10_000),
]


def action_queue(book: pd.DataFrame) -> pd.DataFrame:
    """
    Every customer who should be contacted now, one row each: the reason, the store that should own the outreach,
    the play, and the identified gross opportunity (benchmark gross on a like-for-like replacement).
    """
    today = pd.Timestamp(date.today())
    b = book[book["n_deals"] > 0].copy()
    months = b["months_since_last_deal"]
    lease_days = (pd.to_datetime(b["next_lease_maturity"]) - today).dt.days

    lease_due = lease_days.between(0, 120)
    overdue = (
        (b["n_deals"] >= 2)
        & b["cadence_months"].notna()
        & (months >= b["cadence_months"] + 3)
        & (months <= b["cadence_months"] + 30)
    )
    high_value_cut = b["lifetime_revenue"].quantile(0.70)
    lapsed_high_value = (
        (b["customer_segment"] == "Lapsed / At-Risk") & (b["lifetime_revenue"] >= high_value_cut) & (months >= 36)
    )
    churn = (b["churn_risk_score"].fillna(0) >= 0.62) & months.between(18, 48)

    # Lowest priority first, so the most actionable reason overwrites the rest.
    b["reason"] = pd.NA
    b.loc[churn, "reason"] = "Churn-risk spike"
    b.loc[lapsed_high_value, "reason"] = "Lapsed high-value"
    b.loc[overdue, "reason"] = "Overdue for next vehicle"
    b.loc[lease_due, "reason"] = "Lease maturing"

    q = b[b["reason"].notna()].copy()
    if q.empty:
        return q

    is_lease = q["reason"] == "Lease maturing"
    q["store"] = q["lease_store"].where(is_lease, q["last_store"])
    q["vehicle"] = q["lease_vehicle"].where(is_lease, q["last_brand"].astype(str) + " " + q["last_model"].astype(str))
    q["opportunity_amt"] = gross_series(q["last_brand"])
    q["lease_days"] = lease_days.reindex(q.index)
    q["when_days"] = np.where(is_lease, q["lease_days"].fillna(0), np.nan)
    q["play"] = q["reason"].map(REASON_PLAY)
    q["_prio"] = q["reason"].map({r: i for i, r in enumerate(REASON_PRIORITY)})
    # Lease maturities soonest first; everything else by the biggest opportunity.
    q["_order"] = np.where(is_lease, q["lease_days"].fillna(999), -q["opportunity_amt"])
    return q.sort_values(["_prio", "_order"])


def book_state(book: pd.DataFrame) -> list[dict]:
    b = book[book["n_deals"] > 0]
    if b.empty:
        return []
    months = b["months_since_last_deal"].fillna(9999)
    has_lease = pd.to_datetime(b["next_lease_maturity"], errors="coerce").notna()
    out = []
    for name, lo, hi in BOOK_BANDS:
        in_band = (months >= lo) & (months < hi)
        selected = (in_band | has_lease) if name == "Active" else (in_band & ~has_lease)
        out.append({"band": name, "customers": int(selected.sum()),
                    "lifetime_value": float(b.loc[selected, "lifetime_revenue"].sum())})
    return out


def segment_panel(df: pd.DataFrame) -> list[dict]:
    """One row per customer segment, for campaign planning."""
    rows, total = [], len(df)
    for seg in SEGMENT_ORDER:
        g = df[df["customer_segment"] == seg]
        if g.empty:
            continue
        deals = g["lifetime_deals"].sum()
        buyers = g[g["lifetime_deals"] > 0]
        rows.append({
            "segment": seg,
            "customers": int(len(g)),
            "share_pct": round(100 * len(g) / total, 1),
            "lifetime_revenue": float(g["lifetime_revenue"].sum()),
            "avg_deal_value": float(buyers["avg_deal_value"].mean() or 0),
            "repeat_rate_pct": float(100 * (buyers["number_of_past_purchases"] >= 2).mean()) if len(buyers) else 0.0,
            "lease_pct": float(100 * g["lease_deals"].sum() / deals) if deals else 0.0,
            "median_income": float(g["annual_income"].median() or 0),
            "avg_credit": float(g["credit_score"].mean() or 0),
            "months_since_deal": float(buyers["months_since_last_deal"].median()) if len(buyers) else None,
        })
    return rows


# ─────────────────────────────────────────────────────────────────────────────
# One customer: what outreach needs to know, and nothing else
# ─────────────────────────────────────────────────────────────────────────────
def queue_summary(queue: pd.DataFrame) -> list[dict]:
    """One row per reason in the outreach queue, most actionable first: how many customers, the identified gross, the play."""
    if queue is None or queue.empty:
        return []
    out = []
    for reason in REASON_PRIORITY:
        g = queue[queue["reason"] == reason]
        if g.empty:
            continue
        days = g["when_days"].dropna()
        out.append({"reason": reason, "play": REASON_PLAY[reason], "customers": int(len(g)),
                    "opportunity_amt": float(g["opportunity_amt"].sum()),
                    "soonest_days": int(days.min()) if len(days) else None})
    return out


def neighbours(queue: pd.DataFrame, customer_id: str) -> dict | None:
    """Where a customer sits in the contact list (its own order) and who is before and after them; None when not listed."""
    if queue is None or queue.empty:
        return None
    ids = queue["customer_id"].tolist()
    if customer_id not in ids:
        return None
    i = ids.index(customer_id)
    return {"index": i + 1, "total": len(ids), "prev_id": ids[i - 1] if i > 0 else None,
            "next_id": ids[i + 1] if i < len(ids) - 1 else None}


def _clean(v):
    """A plain Python value for JSON: NaN and NaT become None, timestamps become ISO dates."""
    if v is None or (not isinstance(v, (str, bool)) and pd.isna(v)):
        return None
    if isinstance(v, pd.Timestamp):
        return v.date().isoformat()
    if hasattr(v, "item"):
        return v.item()
    return v


def profile(row: pd.Series, deals: pd.DataFrame, queue_row: pd.Series | None, store_ids: dict[str, str]) -> dict:
    """
    Everything the customer's page shows. Deliberately narrow: identity as a name and place, the relationship with the group
    (deals, value, cycle, risk, lease) and why they are on the contact list. Age, gender, nationality, occupation, income and credit
    score never leave the server here (the lead model keeps nationality out of scoring on purpose; none of them help a phone call).
    """
    today = pd.Timestamp(date.today())
    maturity = pd.to_datetime(row.get("next_lease_maturity"), errors="coerce")
    lease = None
    if pd.notna(maturity):
        lease = {"maturity_date": maturity.date().isoformat(), "days": int((maturity - today).days),
                 "vehicle": _clean(row.get("lease_vehicle")), "store": _clean(row.get("lease_store")),
                 "store_id": store_ids.get(str(row.get("lease_store")))}
    why = None
    if queue_row is not None:
        store = _clean(queue_row.get("store"))
        why = {"reason": queue_row["reason"], "play": queue_row["play"], "when_days": _clean(queue_row.get("when_days")),
               "vehicle": _clean(queue_row.get("vehicle")), "opportunity_amt": float(queue_row["opportunity_amt"]),
               "store": store, "store_id": store_ids.get(str(store)) if store else None}
    history = []
    if deals is not None and not deals.empty:
        for d in deals.itertuples(index=False):
            history.append({
                "date": _clean(d.sale_date), "vehicle": f"{d.brand} {d.model}".strip(), "category": _clean(d.vehicle_category),
                "financing": _clean(d.financing_type), "lease_maturity": _clean(d.lease_maturity_date),
                "revenue": _clean(d.revenue), "units": _clean(d.units), "store": _clean(d.store), "store_id": _clean(d.store_id),
            })
    return {
        "customer": {
            "customer_id": str(row["customer_id"]), "name": _clean(row.get("name")), "customer_type": _clean(row.get("customer_type")),
            "city": _clean(row.get("city")), "region": _clean(row.get("region")), "segment": _clean(row.get("customer_segment")),
            "email_opt_in": _clean(row.get("email_opt_in")), "preferred_fuel": _clean(row.get("preferred_fuel_type")),
            "preferred_category": _clean(row.get("preferred_vehicle_category")),
        },
        "relationship": {
            "lifetime_revenue": float(row.get("lifetime_revenue") or 0.0), "deals": int(row.get("n_deals") or 0),
            "first_deal": _clean(row.get("first_deal")), "last_deal": _clean(row.get("last_deal")),
            "months_since_last_deal": _clean(row.get("months_since_last_deal")), "cadence_months": _clean(row.get("cadence_months")),
            "churn_risk": _clean(row.get("churn_risk_score")), "loyalty": _clean(row.get("loyalty_score")),
            "marketing_response": _clean(row.get("marketing_response_score")),
        },
        "lease": lease, "why": why, "deals": history,
    }
