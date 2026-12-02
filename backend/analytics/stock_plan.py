"""
Stock plan: for each vehicle line, should the dealer order, hold or reduce, how many units, and what is it worth.

Built on the same latest-snapshot position frame as the Inventory tab (`inventory_health.position_frame`), so the plan
and the worklists agree, with two additions that make it forward-looking and honest:

* Demand is scaled to the ONE measured forecast. The inventory data carries a per-line 30-day demand figure; that
  figure supplies the mix across lines, and the measured group forecast supplies the level (`demand_scale`).
* Every figure comes from stated assumptions (floorplan rate, target days' supply, gross margin) that a dealer can replace
  with their own (`tenancy/settings.py`); the defaults are generic and unvalidated, see
  docs/research/generic-dealer-assumptions.md.

Rules (per vehicle, summed over the stores in scope):
    net position   = on hand + inbound (in transit + on order)
    daily demand   = scaled 30-day demand / 30
    ORDER   when the net position no longer covers the lead time plus a safety buffer (SAFETY_DAYS of demand): an order
            placed later would arrive after the lot ran dry. Quantity brings the position up to lead time + target days.
    REDUCE  when units on hand already cover more than the healthy-high line (or demand is almost nil): stop ordering and
            move the surplus (defer inbound if any).
    HOLD    otherwise.
Money: ORDER is sized by the gross put at risk if nothing is ordered (units short over the lead time x price x gross
margin) and the capital the order needs. REDUCE is sized by the capital tied up in the surplus and its floorplan carry
per month. They are different measures (one-off vs per month) and are shown as such, never added together.

Pure functions over pandas frames: no database, no web framework.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from backend.analytics import inventory_health as health

DEFAULTS = {"floorplan_apr_pct": health.FLOORPLAN_APR * 100, "target_days_supply": 60.0,
            "gross_margin_pct": health.NEW_VEHICLE_GROSS_MARGIN * 100}
SAFETY_DAYS = 14                 # buffer on top of the lead time before an order is triggered (a generic default)
# Sane limits for the dealer-editable figures. Outside them a value is a typo, not a policy: it is ignored here and rejected
# when saved (tenancy/settings.py shares these).
RANGES = {"floorplan_apr_pct": (0.5, 25.0), "target_days_supply": (20, 180), "gross_margin_pct": (0.5, 40.0)}
MIN_DAILY_DEMAND = 0.02          # under ~1 unit every 50 days a line is treated as not selling
SCALE_BOUNDS = (0.5, 2.0)        # outside this the forecast and the inventory data disagree too much to blend silently
TRANSFER_SHORT_DAYS = 14         # a store with less cover than this (on hand + inbound) runs dry before a new order can land
TRANSFER_TARGET_DAYS = 30        # a transfer tops the short store up to about a month of its own demand
ROW_LIMIT = 200                  # only bounds the payload: every vehicle that needs ordering is listed
STORE_ROWS_MAX = 1000
ACTIONS_MAX = 500


def demand_basis(snap: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """
    Where per-line demand comes from. The inventory data's own 30-day demand column when it has one; otherwise what each line
    actually sold in the last 30 days; otherwise nothing ("none"), in which case no plan is made. Never silently treat missing
    demand as zero: that would tell a dealer to reduce everything.
    """
    forecast_total = float(snap["demand_forecast_30d"].fillna(0).clip(lower=0).sum()) if "demand_forecast_30d" in snap else 0.0
    if forecast_total > 0:
        return snap, "inventory_forecast"
    sold = snap["units_sold_last_30d"].fillna(0).clip(lower=0) if "units_sold_last_30d" in snap else None
    if sold is not None and float(sold.sum()) > 0:
        df = snap.copy()
        df["demand_forecast_30d"] = sold
        df["_daily_demand"] = sold / 30.0
        return df, "recent_sales"
    return snap, "none"


def align_to_forecast(raw: pd.DataFrame, forecast_next_month: float | None) -> tuple[pd.DataFrame, dict]:
    """
    The inventory snapshot with its per-line demand put on the same footing as the Demand Forecast: the dealer file's own figures
    give each line's share, and the measured forecast for next month sets the total (see `demand_scale`). Days of supply is
    recomputed from that demand so every card, chart and list on the Inventory page, the stock plan, and the Overview's stock
    plays read one demand. Returns (frame, {"source", "scale", "status"}); when no forecast applies the demand is unchanged.
    """
    frame, source = demand_basis(raw)
    scale, status = demand_scale(frame, forecast_next_month)
    out = frame.copy()
    out["demand_forecast_30d"] = out["demand_forecast_30d"].fillna(0).clip(lower=0) * scale
    daily = out["demand_forecast_30d"] / 30.0
    # same definition the repository uses: no demand means "will never sell at this rate", shown as 999
    out["days_of_supply"] = (out["current_stock"] / daily.replace(0, np.nan)).fillna(999).clip(upper=999).round(0)
    return out, {"source": source, "scale": scale, "status": status}


def resolve_assumptions(overrides: dict | None) -> dict:
    """Defaults, replaced by any dealer-supplied figures. `supplied` lists which ones came from the dealer."""
    clean = {}
    for k, v in (overrides or {}).items():
        try:
            number = float(v)
        except (TypeError, ValueError):
            continue
        if k in RANGES and RANGES[k][0] <= number <= RANGES[k][1]:
            clean[k] = number
    return {**DEFAULTS, **clean, "supplied": sorted(clean)}


def demand_scale(snap: pd.DataFrame, forecast_next_month: float | None) -> tuple[float, str]:
    """
    Level adjustment from the measured forecast: forecast / the inventory data's own 30-day demand total. Returns
    (scale, status) where status is 'applied', 'no_forecast', 'no_demand' or 'out_of_range' (scale is 1.0 unless applied).
    """
    base = float(snap["demand_forecast_30d"].clip(lower=0).sum())
    if not forecast_next_month or forecast_next_month <= 0:
        return 1.0, "no_forecast"
    if base <= 0:
        return 1.0, "no_demand"
    ratio = float(forecast_next_month) / base
    if not SCALE_BOUNDS[0] <= ratio <= SCALE_BOUNDS[1]:
        return 1.0, "out_of_range"
    return ratio, "applied"


def _lines(snap: pd.DataFrame, scale: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(one row per vehicle across the stores, the per-store rows it was built from)."""
    df = snap.copy()
    df["_daily"] = df["_daily_demand"] * scale
    df["_lead"] = df["supplier_lead_time_days"].fillna(30).astype(float)
    df["_lead_x_demand"] = df["_lead"] * df["_daily"]
    df["_aged_units"] = df["current_stock"].where(df["days_in_stock"] > health.AGED_DEFAULT_DAYS, 0)
    agg = df.groupby("vehicle_id").agg(
        brand=("brand", "first"), model=("model", "first"), variant=("variant", "first"),
        on_hand=("current_stock", "sum"), inbound=("_inbound", "sum"), daily=("_daily", "sum"),
        lead_x_demand=("_lead_x_demand", "sum"), lead_mean=("supplier_lead_time_days", "mean"),
        price=("price", "mean"), aged_units=("_aged_units", "sum"), stores=("dealer_id", "nunique"),
    ).reset_index()
    agg["lead"] = np.where(agg["daily"] > 0, agg["lead_x_demand"] / agg["daily"].replace(0, np.nan), agg["lead_mean"]).astype(float)
    agg["lead"] = agg["lead"].fillna(30.0)
    agg["price"] = agg["price"].fillna(0.0)
    return agg, df


def split_by_store(stores: pd.DataFrame, order: dict, cover: float, price: float, invoice: float) -> list[dict]:
    """
    Split one vehicle's group order across the stores that need it, so the quantities, the capital and the gross at risk add up
    exactly to the group figures on the Order list. A store's weight is its own shortfall against the same rule
    (demand x (lead time + target days) minus what it holds and has coming); a store that is long gets nothing, and the
    rounding uses the largest-remainder method so the whole units add up to the order.
    """
    qty = int(order["qty"])
    d = stores.copy()
    d["_net"] = d["current_stock"].astype(float) + d["_inbound"].astype(float)
    d["_need"] = (d["_daily"] * (d["_lead"] + cover) - d["_net"]).clip(lower=0.0)
    weights = d["_need"]
    if float(weights.sum()) <= 1e-9:                         # the group is short only through rounding: follow demand instead
        weights = d["_daily"].clip(lower=0.0)
    if float(weights.sum()) <= 1e-9:
        weights = pd.Series(1.0, index=d.index)
    raw = qty * weights / float(weights.sum())
    base = np.floor(raw).astype(int)
    for idx in (raw - base).sort_values(ascending=False, kind="stable").index[: qty - int(base.sum())]:
        base[idx] += 1
    out = []
    for idx, share in base.items():
        if share <= 0:
            continue
        r = d.loc[idx]
        daily = float(r["_daily"])
        out.append({
            "vehicle": order["vehicle"], "vehicle_id": order["vehicle_id"], "dealer": r.get("dealer_name"), "dealer_id": _store_id(r.get("dealer_id")),
            "on_hand": int(r["current_stock"]), "inbound": int(r["_inbound"]),
            "monthly_demand": round(daily * 30, 1),
            "net_days_supply": None if daily < MIN_DAILY_DEMAND else round(float(r["_net"]) / daily),
            "lead_days": int(round(float(r["_lead"]))), "qty": int(share),
            "gross_at_risk": round(order["gross_at_risk"] * share / qty, 2),
            "capital_needed": round(share * price * invoice, 2),
        })
    return sorted(out, key=lambda x: -x["qty"])


def _vehicle_name(brand, model, variant) -> str:
    return f"{brand} {model} {variant if isinstance(variant, str) else ''}".strip()


def plan_transfers(stores: pd.DataFrame, price_of: dict, margin: float, high: float) -> list[dict]:
    """
    Moves of cars between the dealer's own stores: a store that sells a vehicle but will run dry within TRANSFER_SHORT_DAYS
    (before any new order can land) is topped up from a store that holds more than the healthy-high days of its own demand (or holds a
    vehicle it does not sell). A move changes where stock sits, not how much the group holds, so it does not change the group's
    order quantity. Money is the gross protected: units the short store would miss over the lead time, at price x margin.
    """
    out: list[dict] = []
    if stores.empty:
        return out
    for vid, d in stores.groupby("vehicle_id"):
        if len(d) < 2:
            continue
        name = _vehicle_name(d["brand"].iloc[0], d["model"].iloc[0], d["variant"].iloc[0])
        price = float(price_of.get(vid, 0.0))
        receivers, senders = [], []
        for _, r in d.iterrows():
            daily, on_hand, inbound = float(r["_daily"]), int(r["current_stock"]), int(r["_inbound"])
            net = on_hand + inbound
            selling = daily >= MIN_DAILY_DEMAND
            if selling and net / daily < TRANSFER_SHORT_DAYS:
                need = int(np.ceil(daily * TRANSFER_TARGET_DAYS - net))
                if need >= 1:
                    receivers.append({"r": r, "need": need, "daily": daily, "net": net})
                continue
            spare = on_hand - (int(np.ceil(daily * high)) if selling else 0)
            if spare >= 1:
                senders.append({"r": r, "spare": spare, "daily": daily})
        receivers.sort(key=lambda x: -x["daily"])
        senders.sort(key=lambda x: -x["spare"])
        for rc in receivers:
            for sd in senders:
                if rc["need"] <= 0:
                    break
                qty = min(rc["need"], sd["spare"])
                if qty < 1:
                    continue
                rc["need"] -= qty
                sd["spare"] -= qty
                short = max(0.0, rc["daily"] * float(rc["r"]["_lead"]) - rc["net"])
                out.append({
                    "vehicle": name, "vehicle_id": vid, "qty": int(qty),
                    "from_dealer": sd["r"].get("dealer_name"), "from_dealer_id": _store_id(sd["r"].get("dealer_id")), "from_on_hand": int(sd["r"]["current_stock"]),
                    "from_monthly_demand": round(sd["daily"] * 30, 1),
                    "from_days_supply": None if sd["daily"] < MIN_DAILY_DEMAND else round(int(sd["r"]["current_stock"]) / sd["daily"]),
                    "to_dealer": rc["r"].get("dealer_name"), "to_dealer_id": _store_id(rc["r"].get("dealer_id")), "to_on_hand": int(rc["r"]["current_stock"]), "to_inbound": int(rc["r"]["_inbound"]),
                    "to_monthly_demand": round(rc["daily"] * 30, 1), "to_days_supply": round(rc["net"] / rc["daily"]),
                    "gross_protected": round(min(qty, short) * price * margin, 2),
                })
    out.sort(key=lambda x: -x["gross_protected"])
    return out


def build_actions(orders: list[dict], by_store: list[dict], reduces: list[dict], transfers: list[dict], id_prefix: str = "") -> list[dict]:
    """
    The plan as a to-do list a dealer can approve or skip, ranked: orders first (most gross at risk first), then moves between
    their own stores, then deferring inbound units on lines that are overstocked, then clearing surplus. Each action carries the
    figures its sentence needs; the id changes when the recommendation does, so an earlier "skip" never hides a new one.
    `id_prefix` keeps the ids of a single-store view apart from the group's, so an approval in one never marks the other.
    """
    stores_of: dict[str, list[dict]] = {}
    for b in by_store:
        stores_of.setdefault(b["vehicle_id"], []).append({"dealer": b["dealer"], "dealer_id": b["dealer_id"], "qty": b["qty"],
                                                          "capital_needed": b["capital_needed"]})
    acts: list[dict] = []
    for o in orders:
        acts.append({"id": f"{id_prefix}order:{o['vehicle_id']}:{o['qty']}", "kind": "order", "vehicle_id": o["vehicle_id"], "vehicle": o["vehicle"], "qty": o["qty"],
                     "urgent": bool(o["stockout_before_arrival"]), "stores": stores_of.get(o["vehicle_id"], []),
                     "gross_at_risk": o["gross_at_risk"], "capital_needed": o["capital_needed"], "on_hand": o["on_hand"],
                     "inbound": o["inbound"], "net_days_supply": o["net_days_supply"], "lead_days": o["lead_days"],
                     "monthly_demand": o["monthly_demand"]})
    for t in transfers:
        acts.append({"id": f"{id_prefix}transfer:{t['vehicle_id']}:{t['from_dealer_id'] or t['from_dealer']}:{t['to_dealer_id'] or t['to_dealer']}:{t['qty']}",
                     "kind": "transfer", "urgent": True, **t})
    defers = []
    for r in reduces:
        unit_capital = r["capital_tied"] / r["qty"] if r["qty"] else 0.0
        if r["defer_inbound"] > 0:
            defers.append({"id": f"{id_prefix}defer:{r['vehicle_id']}:{r['defer_inbound']}", "kind": "defer", "urgent": False, "vehicle_id": r["vehicle_id"], "vehicle": r["vehicle"],
                           "qty": r["defer_inbound"], "on_hand": r["on_hand"], "net_days_supply": r["net_days_supply"],
                           "monthly_demand": r["monthly_demand"], "not_selling": r["not_selling"],
                           "capital_avoided": round(r["defer_inbound"] * unit_capital, 2)})
    defers.sort(key=lambda x: -x["capital_avoided"])
    acts.extend(defers)
    for r in reduces:
        acts.append({"id": f"{id_prefix}clear:{r['vehicle_id']}:{r['qty']}", "kind": "clear", "urgent": False, "vehicle_id": r["vehicle_id"], "vehicle": r["vehicle"], "qty": r["qty"],
                     "capital_tied": r["capital_tied"], "carry_per_month": r["carry_per_month"], "not_selling": r["not_selling"],
                     "aged_units": r["aged_units"], "on_hand": r["on_hand"], "net_days_supply": r["net_days_supply"],
                     "monthly_demand": r["monthly_demand"]})
    return acts


def _store_id(value):
    return None if value is None or (isinstance(value, float) and np.isnan(value)) else str(value)


def apply_commitments(positions: pd.DataFrame, committed: list[dict]) -> pd.DataFrame:
    """
    The position frame as it would stand if the dealer carried out these actions (taken from the plan's own action list):
    an order adds its per-store quantities to what is inbound, a deferral removes inbound units, a clear removes units from the
    stores holding the most days of supply, and a move shifts units between the two stores. It is a projection, not a record
    that anything was ordered or sold: once the real stock data shows the change, the commitment is redundant.
    """
    df = positions.copy()
    df["_inbound"] = df["_inbound"].astype(float)
    df["current_stock"] = df["current_stock"].astype(float)
    was_inbound, was_stock = df["_inbound"].copy(), df["current_stock"].copy()
    ids = df["dealer_id"].map(_store_id)
    for a in committed:
        of_vehicle = df["vehicle_id"] == a["vehicle_id"]
        if a["kind"] == "order":
            for s in a["stores"]:
                hit = df.index[of_vehicle & (ids == _store_id(s["dealer_id"]))][:1]
                df.loc[hit, "_inbound"] += s["qty"]
        elif a["kind"] == "transfer":
            src = df.index[of_vehicle & (ids == _store_id(a["from_dealer_id"]))][:1]
            dst = df.index[of_vehicle & (ids == _store_id(a["to_dealer_id"]))][:1]
            if len(src) and len(dst):
                moved = min(float(a["qty"]), float(df.loc[src[0], "current_stock"]))
                df.loc[src, "current_stock"] -= moved
                df.loc[dst, "current_stock"] += moved
        elif a["kind"] in ("defer", "clear"):
            column = "_inbound" if a["kind"] == "defer" else "current_stock"
            rows = df[of_vehicle].copy()
            rows["_key"] = rows[column] if a["kind"] == "defer" else rows["current_stock"] / rows["_daily_demand"].clip(lower=MIN_DAILY_DEMAND)
            left = float(a["qty"])
            for idx in rows.sort_values("_key", ascending=False, kind="stable").index:
                take = min(left, float(df.loc[idx, column]))
                df.loc[idx, column] -= take
                left -= take
                if left <= 0:
                    break
    df["_inbound"] = df["_inbound"].round().astype(int)
    df["current_stock"] = df["current_stock"].round().astype(int)
    df["_net_position"] = df["current_stock"] + df["_inbound"]
    # Keep the raw columns the position frame is derived from in step, so `position_frame` (and the KPIs and coverage built on it)
    # can be re-run on the result: inbound lives in `units_ordered` + `transit_stock`, and what a store costs to hold scales with its stock.
    for col in ("units_ordered", "transit_stock"):
        if col in df:
            df[col] = df[col].fillna(0).astype(float)
    if "units_ordered" in df and "transit_stock" in df:
        for idx in df.index[(df["_inbound"] - was_inbound).abs() > 1e-9]:
            delta = float(df.loc[idx, "_inbound"] - was_inbound[idx])
            if delta > 0:
                df.loc[idx, "units_ordered"] += delta
                continue
            for col in ("units_ordered", "transit_stock"):          # an approved deferral takes from what is on order first
                used = min(-delta, float(df.loc[idx, col]))
                df.loc[idx, col] -= used
                delta += used
    ratio = (df["current_stock"] / was_stock.replace(0, np.nan)).fillna(1.0)
    for col in ("estimated_holding_cost", "inventory_value_amt"):
        if col in df:
            df[col] = df[col] * ratio
    return df


def resolve_committed(plan: dict, committed_ids: list[str] | None) -> list[dict]:
    """The plan's actions that these ids name, once each, in the order given; ids that match nothing are dropped."""
    by_id = {a["id"]: a for a in plan.get("actions", [])}
    return [by_id[i] for i in dict.fromkeys(committed_ids or []) if i in by_id]


def build_plan_with_commitments(positions: pd.DataFrame, committed_ids: list[str] | None, **plan_kwargs) -> tuple[dict, list[dict], dict | None]:
    """
    (plan, committed, before). `committed_ids` are action ids from the plan on the data as it stands; ids that no longer match an
    action (the recommendation changed) are ignored. When any match, the plan is rebuilt as if they were carried out, `committed`
    lists those actions as they were, and `before` carries the summaries of the plan without them, for a before/after.
    """
    plan = build_plan(positions, **plan_kwargs)
    committed = resolve_committed(plan, committed_ids)
    if not committed:
        return plan, [], None
    before = {"summary": plan["summary"], "actions_summary": plan["actions_summary"]}
    return build_plan(apply_commitments(positions, committed), **plan_kwargs), committed, before


def build_plan(snap: pd.DataFrame, *, forecast_next_month: float | None = None, assumptions: dict | None = None,
               rows: int = ROW_LIMIT, id_prefix: str = "") -> dict:
    """The order / hold / reduce plan for the position frame `snap` (output of `position_frame`)."""
    snap, demand_source = demand_basis(snap)
    if demand_source == "none":
        return {"status": "no_demand_data", "order": [], "reduce": [], "actions": [], "actions_summary": {
                    "total": 0, "order": 0, "transfer": 0, "defer": 0, "clear": 0, "gross_at_risk": 0.0, "gross_protected_by_moves": 0.0,
                    "capital_free": 0.0, "carry_per_month": 0.0}, "by_store": [], "by_store_total": 0, "hold_count": 0, "lines": 0,
                "pipeline_covered": {"lines": 0, "inbound_units": 0}, "demand_source": "none",
                "summary": {"order_stores": 0, "order_lines": 0, "order_units": 0, "order_capital": 0.0, "gross_at_risk": 0.0, "reduce_lines": 0,
                            "reduce_units": 0, "capital_tied": 0.0, "carry_per_month": 0.0},
                "demand_scale": 1.0, "demand_scale_status": "no_demand",
                "assumptions": {**{k: resolve_assumptions(assumptions)[k] for k in DEFAULTS}, "supplied": resolve_assumptions(assumptions)["supplied"]}}
    a = resolve_assumptions(assumptions)
    apr, cover, margin = a["floorplan_apr_pct"] / 100.0, a["target_days_supply"], a["gross_margin_pct"] / 100.0
    scale, scale_status = demand_scale(snap, forecast_next_month)
    lines, store_rows = _lines(snap, scale)
    invoice = health.INVOICE_COST_FACTOR
    low, high = health.DAYS_SUPPLY_HEALTHY_LOW, health.DAYS_SUPPLY_HEALTHY_HIGH   # reported; `high` is the reduce line

    orders, reduces, hold = [], [], 0
    covered_lines, covered_units = 0, 0
    for r in lines.itertuples(index=False):
        name = _vehicle_name(r.brand, r.model, r.variant)
        net = float(r.on_hand + r.inbound)
        daily = float(r.daily)
        base = {"vehicle": name, "stores": int(r.stores), "on_hand": int(r.on_hand), "inbound": int(r.inbound),
                "monthly_demand": round(daily * 30, 1), "lead_days": int(round(r.lead)),
                "net_days_supply": None if daily < MIN_DAILY_DEMAND else round(net / daily)}
        selling = daily >= MIN_DAILY_DEMAND
        trigger = daily * (r.lead + SAFETY_DAYS)
        if selling and r.inbound > 0 and r.on_hand < trigger <= net:
            covered_lines += 1                      # low on the lot, but what is already on order or in transit covers it
            covered_units += int(r.inbound)

        if selling and net < daily * (r.lead + SAFETY_DAYS):
            qty = max(1, int(np.ceil(daily * (r.lead + cover) - net)))
            short_in_lead = max(0.0, daily * r.lead - net)
            orders.append({**base, "vehicle_id": r.vehicle_id, "action": "order", "qty": qty, "gross_at_risk": round(short_in_lead * r.price * margin, 2),
                           "capital_needed": round(qty * r.price * invoice, 2),
                           "stockout_before_arrival": bool(short_in_lead > 0)})
        elif r.on_hand > 0 and (not selling or r.on_hand / daily > high):
            surplus = int(r.on_hand if not selling else r.on_hand - np.ceil(daily * high))
            if surplus >= 1:
                capital = surplus * r.price * invoice
                reduces.append({**base, "vehicle_id": r.vehicle_id, "action": "reduce", "qty": surplus, "capital_tied": round(capital, 2),
                                "carry_per_month": round(capital * apr / 12, 2), "defer_inbound": int(r.inbound),
                                "not_selling": not selling, "aged_units": int(r.aged_units)})
            else:
                hold += 1
        else:
            hold += 1

    orders.sort(key=lambda x: (x["gross_at_risk"], x["capital_needed"]), reverse=True)
    reduces.sort(key=lambda x: x["capital_tied"], reverse=True)
    price_of = dict(zip(lines["vehicle_id"], lines["price"]))
    by_store: list[dict] = []
    for o in orders:
        rows_for = store_rows[store_rows["vehicle_id"] == o["vehicle_id"]]
        by_store.extend(split_by_store(rows_for, o, cover, float(price_of.get(o["vehicle_id"], 0.0)), invoice))
    transfers = plan_transfers(store_rows, price_of, margin, high)
    actions = build_actions(orders, by_store, reduces, transfers, id_prefix)
    capital_free = sum(x["capital_tied"] for x in reduces) + sum(a["capital_avoided"] for a in actions if a["kind"] == "defer")
    return {
        "order": orders[:rows], "reduce": reduces[:rows], "hold_count": hold, "lines": int(len(lines)),
        "by_store": by_store[:STORE_ROWS_MAX], "by_store_total": len(by_store),
        "actions": actions[:ACTIONS_MAX],
        "actions_summary": {
            "total": len(actions), "order": len(orders), "transfer": len(transfers),
            "defer": sum(1 for a in actions if a["kind"] == "defer"), "clear": len(reduces),
            "gross_at_risk": round(sum(o["gross_at_risk"] for o in orders), 2),
            "gross_protected_by_moves": round(sum(t["gross_protected"] for t in transfers), 2),
            "capital_free": round(capital_free, 2), "carry_per_month": round(sum(x["carry_per_month"] for x in reduces), 2),
        },
        "summary": {
            "order_stores": len({b["dealer"] for b in by_store}),
            "order_lines": len(orders), "order_units": int(sum(o["qty"] for o in orders)),
            "order_capital": round(sum(o["capital_needed"] for o in orders), 2),
            "gross_at_risk": round(sum(o["gross_at_risk"] for o in orders), 2),
            "reduce_lines": len(reduces), "reduce_units": int(sum(x["qty"] for x in reduces)),
            "capital_tied": round(sum(x["capital_tied"] for x in reduces), 2),
            "carry_per_month": round(sum(x["carry_per_month"] for x in reduces), 2),
        },
        "pipeline_covered": {"lines": covered_lines, "inbound_units": covered_units}, "demand_source": demand_source,
        "demand_scale": round(scale, 3), "demand_scale_status": scale_status,
        "assumptions": {**{k: a[k] for k in DEFAULTS}, "supplied": a["supplied"], "healthy_low_days": low,
                        "healthy_high_days": high, "invoice_cost_factor": invoice, "safety_days": SAFETY_DAYS},
    }
