"""
Year-over-year attribution for the Comparative Analytics tab.

BI dashboards show "+1.4% vs last year" and stop. This module decomposes that
move into parts a dealer principal can act on differently:

  - **selling days**   the calendar handed you (or took away) trading days
  - **network**        rooftops opened / closed since last year (M&A, not ops)
  - **price & mix**    (revenue only) higher transaction prices / a richer mix,
                        not more metal sold
  - **comp volume**    same rooftops, same trading intensity, selling more or
                        fewer units: the part the group actually *ran*

"Controllable YoY" is that last part expressed as a rate. It is deliberately a
same-store, selling-day-adjusted number, the retail "comp" metric: because
without an external market-sales feed that is the strongest honest claim about
what the group earned versus what it was handed.

The per-entity split (`driver_split`) then uses shift-share against the group as
the benchmark, which *is* valid for one store / brand / segment: each entity's
change is "moved with the group" + (for a store) "its franchise's group-wide
trend" + "the residual that is specific to it".

Everything here is computed from query results and a handful of **statistical**
constants (a z-threshold, a minimum history length). There are no hard-coded
figures about the data, the dates, or the dealer group, change the database and
every number and sentence recomputes.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import func

from backend.db.models import Dealer, Sale
from backend.repositories._filters import apply_sale_filters, trailing_year_windows

# ── Statistical constants (not data) ─────────────────────────────────────────
_SIGNIF_Z = 1.5          # |z| beyond which a YoY move is "outside normal variation"
_MIN_YOY_POINTS = 8      # YoY observations needed to estimate an entity's own volatility
_MIN_SIGMA = 1.0         # floor on the volatility estimate, in units (avoids /0 on flat series)
_MATERIAL_FRAC = 0.002   # a bridge step smaller than this share of the base is folded away

_DIM_COL = {
    "store": "store",
    "brand": "brand",
    "category": "category",
}

# What the two parts of a shift-share split mean, per dimension.
STRUCTURAL_LABEL = {
    "store": "Moved with the group",
    "brand": "Moved with the group",
    "category": "Moved with the group",
}
SPECIFIC_LABEL = {
    "store": "Rooftop-specific",
    "brand": "Franchise-specific",
    "category": "Segment-specific",
}


# ─────────────────────────────────────────────────────────────────────────────
# Windows & scope
# ─────────────────────────────────────────────────────────────────────────────
def resolve_windows(end_date) -> dict:
    """Last 12 whole calendar months to `end_date`, and the 12 before that (the one shared definition)."""
    return trailing_year_windows(end_date)


def _scope(filters: dict) -> dict:
    """Sidebar filters minus the date window (this module sets its own)."""
    return {k: v for k, v in (filters or {}).items()
            if k not in ("start_date", "end_date")}


def _period_frame(session, filters: dict, start, end) -> pd.DataFrame:
    """Units / revenue for the window, grouped store × brand × segment.
    One query; the caller aggregates to whatever dimension it needs."""
    q = session.query(
        Dealer.dealer_name.label("store"),
        Dealer.dealer_id.label("store_id"),
        Sale.brand.label("brand"),
        Sale.vehicle_category.label("category"),
        func.coalesce(func.sum(Sale.units_sold), 0).label("units"),
        func.coalesce(func.sum(Sale.total_revenue_incl_tax), 0).label("revenue"),
    ).join(Dealer, Sale.dealer_id == Dealer.dealer_id)
    q = apply_sale_filters(q, {**_scope(filters), "start_date": start, "end_date": end})
    q = q.group_by(Dealer.dealer_name, Dealer.dealer_id, Sale.brand, Sale.vehicle_category)
    df = pd.read_sql(q.statement, session.bind)
    for c in ("units", "revenue"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    return df


def _selling_days(session, filters: dict, start, end) -> int:
    q = session.query(func.count(func.distinct(Sale.sale_date)))
    q = apply_sale_filters(q, {**_scope(filters), "start_date": start, "end_date": end})
    return int(q.scalar() or 0)


# ─────────────────────────────────────────────────────────────────────────────
# The bridge (group-level waterfall) + the headline summary
# ─────────────────────────────────────────────────────────────────────────────
def _bridge_core(session, filters: dict) -> dict | None:
    w = resolve_windows((filters or {}).get("end_date"))
    cs, ce = w["cur"]
    ps, pe = w["prior"]

    cur = _period_frame(session, filters, cs, ce)
    pri = _period_frame(session, filters, ps, pe)
    if cur["units"].sum() == 0 and pri["units"].sum() == 0:
        return None

    stores_cur = set(cur.loc[cur["units"] > 0, "store"])
    stores_pri = set(pri.loc[pri["units"] > 0, "store"])
    ss = stores_cur & stores_pri
    opened = stores_cur - stores_pri
    closed = stores_pri - stores_cur

    d0 = _selling_days(session, filters, ps, pe)
    d1 = _selling_days(session, filters, cs, ce)
    day_ratio = (d1 / d0 - 1.0) if d0 else 0.0
    # If the prior window predates the data (or a scope only starts mid-history),
    # the two periods aren't a fair YoY: the caller should caveat, not headline.
    comparable = bool(d0 > 0 and d1 > 0 and d0 >= 0.85 * d1)

    def agg(df, col, stores=None):
        if stores is not None:
            df = df[df["store"].isin(stores)]
        return float(df[col].sum())

    out = {"windows": w, "selling_days": (d0, d1), "comparable": comparable,
           "n_stores": (len(stores_pri), len(stores_cur)),
           "opened": sorted(opened), "closed": sorted(closed),
           "same_store": ss, "cur": cur, "pri": pri}

    for col in ("units", "revenue"):
        v0, v1 = agg(pri, col), agg(cur, col)
        ss_v0, ss_v1 = agg(pri, col, ss), agg(cur, col, ss)
        network = agg(cur, col, opened) - agg(pri, col, closed)
        sd = ss_v0 * day_ratio
        comp = (ss_v1 - ss_v0) - sd
        out[col] = {
            "start": v0, "end": v1, "delta": v1 - v0,
            "selling_days": sd, "network": network,
            "comp": comp, "ss_start": ss_v0, "ss_end": ss_v1,
        }

    # Revenue: split the comp move into "sold more/better metal" vs "price & mix"
    u = out["units"]
    r = out["revenue"]
    atp0 = (r["ss_start"] / u["ss_start"]) if u["ss_start"] else 0.0
    volume_rev = u["comp"] * atp0
    price_rev = r["comp"] - volume_rev
    r["price_mix"] = price_rev
    r["volume"] = volume_rev
    return out


STORY_FOLD_FRACTION = 0.0025   # a part smaller than this share of last year's revenue is folded into "other"


def revenue_story(core: dict | None) -> dict:
    """
    Why revenue moved, as the Monthly Plan tells it: last 12 months against the 12 before, split into parts that add up exactly to
    the change. Money in or out by cause: selling more or fewer cars, higher or lower prices and mix, more or fewer selling days,
    stores opened or closed. Parts too small to matter are folded into "other" so the list stays readable and still adds up.
    """
    if core is None:
        return {"status": "no_prior_year"}
    m = core["revenue"]
    start, end = float(m["start"]), float(m["end"])
    if start <= 0:
        return {"status": "no_prior_year"}
    if not core["comparable"]:
        return {"status": "not_comparable"}
    raw = {"volume": m["volume"], "price_mix": m["price_mix"], "selling_days": m["selling_days"], "network": m["network"]}
    parts, other = [], 0.0
    for key, amount in raw.items():
        amount = float(amount)
        if abs(amount) < STORY_FOLD_FRACTION * start:
            other += amount
        else:
            parts.append({"key": key, "amount": amount})
    parts.sort(key=lambda p: -abs(p["amount"]))
    if other:
        parts.append({"key": "other", "amount": other})
    w = core["windows"]
    iso = lambda d: d.isoformat() if hasattr(d, "isoformat") else str(d)
    return {"status": "ok", "start": start, "end": end, "delta": end - start, "delta_pct": (end / start - 1) * 100,
            "parts": parts, "window_end": iso(w["cur"][1]), "window_start": iso(w["cur"][0]),
            "prior_start": iso(w["prior"][0]) if w.get("prior") else None, "prior_end": iso(w["prior"][1]) if w.get("prior") else None,
            "through": iso(w["through"]) if w.get("through") else None,
            "opened": list(core["opened"]), "closed": list(core["closed"])}


def revenue_story_for(session, filters: dict) -> dict:
    return revenue_story(_bridge_core(session, filters))


def build_bridge(session, filters: dict, measure: str) -> dict | None:
    """Ordered waterfall steps for the active measure, plus reconciliation."""
    core = _bridge_core(session, filters)
    if core is None:
        return None
    is_units = measure == "units"
    m = core["units"] if is_units else core["revenue"]
    base = m["start"] or 1.0

    steps = [("Prior 12 months", m["start"], "absolute")]
    cand = [("Selling days", m["selling_days"]), ("Rooftops opened / closed", m["network"])]
    if not is_units:
        cand += [("Price & mix", m["price_mix"]), ("Comp volume", m["volume"])]
    else:
        cand += [("Comp volume", m["comp"])]

    folded = 0.0
    for label, val in cand:
        if label == "Comp volume":
            steps.append((label, val, "relative"))
            continue
        if val == 0:
            continue                                   # nothing happened here
        if abs(val) < _MATERIAL_FRAC * abs(base):
            folded += val                              # too small to be its own bar
            continue
        steps.append((label, val, "relative"))
    if abs(folded) > 0:
        steps.append(("Other", folded, "relative"))
    steps.append(("Last 12 months", m["end"], "total"))

    return {
        "steps": steps,
        "measure": measure,
        "windows": core["windows"],
        "start": m["start"], "end": m["end"],
        "opened": core["opened"], "closed": core["closed"],
        "selling_days": core["selling_days"],
    }


def summary(session, filters: dict, measure: str) -> dict | None:
    """Headline numbers: total YoY, controllable (comp) YoY, and the spread of
    execution across entities."""
    core = _bridge_core(session, filters)
    if core is None:
        return None
    is_units = measure == "units"
    m = core["units"] if is_units else core["revenue"]

    total_yoy = (m["end"] / m["start"] - 1) * 100 if m["start"] else None
    if is_units:
        controllable_abs = m["comp"]
    else:
        controllable_abs = m["price_mix"] + m["volume"]
    controllable_yoy = (controllable_abs / m["ss_start"] * 100) if m["ss_start"] else None

    # Execution spread: per continuing store, its move vs the group's rate.
    split = driver_split(session, filters, "store", measure)
    spread = {}
    if split is not None and not split.empty:
        cont = split[split["kind"] == "continuing"].copy()
        if not cont.empty and cont["base"].sum() > 0:
            g_ss = cont["cur"].sum() / cont["base"].sum() - 1
            beat = int((cont["specific"] > 0).sum())
            worst = cont.sort_values("own_dev_pct").iloc[0]
            best = cont.sort_values("own_dev_pct").iloc[-1]
            spread = {
                "n_beat": beat, "n_total": int(len(cont)),
                "group_growth_pct": float(g_ss * 100),
                "worst_name": str(worst["name"]), "worst_pct": float(worst["own_dev_pct"]),
                "best_name": str(best["name"]), "best_pct": float(best["own_dev_pct"]),
            }

    return {
        "measure": measure,
        "windows": core["windows"],
        "comparable": core["comparable"],
        "total_yoy_pct": total_yoy,
        "total_end": m["end"], "total_start": m["start"],
        "controllable_yoy_pct": controllable_yoy,
        "controllable_abs": controllable_abs,
        "selling_days": core["selling_days"],
        "n_stores": core["n_stores"],
        "opened": core["opened"], "closed": core["closed"],
        "removed": {  # what "controllable" strips out, in the measure's units
            "selling_days": m["selling_days"],
            "network": m["network"],
            **({"price_mix": m["price_mix"]} if not is_units else {}),
        },
        "spread": spread,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Per-entity split: shift-share against the group
# ─────────────────────────────────────────────────────────────────────────────
def driver_split(session, filters: dict, dimension: str, measure: str) -> pd.DataFrame | None:
    """Each entity's YoY change split by shift-share against the group:
    `structural` = what it would have done growing at the group's same-store rate,
    `specific` = the residual it owns. For a store, `sibling` records how its
    franchise-mates moved, so narration can tell "it's the franchise" from
    "it's this rooftop"."""
    core = _bridge_core(session, filters)
    if core is None:
        return None
    col = "units" if measure == "units" else "revenue"
    dim = _DIM_COL.get(dimension, "store")
    cur, pri, ss = core["cur"], core["pri"], core["same_store"]

    cur_ss = cur[cur["store"].isin(ss)]
    pri_ss = pri[pri["store"].isin(ss)]
    g0 = float(pri_ss[col].sum())
    g1 = float(cur_ss[col].sum())
    g_ss = (g1 / g0 - 1) if g0 else 0.0

    cur_e = cur.groupby(dim)[col].sum()
    pri_e = pri.groupby(dim)[col].sum()
    brand_of = cur.groupby(dim)["brand"].first().to_dict() if dim == "store" else {}

    # per-brand same-store growth + rooftop count, for the sibling read
    if dim == "store":
        pb = pri_ss.groupby("brand")[col].sum()
        cb = cur_ss.groupby("brand")[col].sum()
        brand_n = cur_ss.groupby("brand")["store"].nunique().to_dict()
        brand_g = {b: (float(cb.get(b, 0)) / float(pb.get(b, 0)) - 1) if pb.get(b, 0) else np.nan
                   for b in set(pb.index) | set(cb.index)}

    rows = []
    for name in sorted(set(cur_e.index) | set(pri_e.index)):
        c = float(cur_e.get(name, 0.0))
        p = float(pri_e.get(name, 0.0))
        if p <= 0 and c > 0:
            rows.append(dict(name=name, kind="new", base=0.0, cur=c,
                             total=c, structural=0.0, specific=c, sibling=np.nan))
            continue
        if c <= 0 and p > 0:
            rows.append(dict(name=name, kind="gone", base=p, cur=0.0,
                             total=-p, structural=0.0, specific=-p, sibling=np.nan))
            continue
        if p <= 0:
            continue
        total = c - p
        structural = p * g_ss
        specific = total - structural
        sibling = np.nan
        if dim == "store":
            b = brand_of.get(name)
            # sibling deviation = how the rest of this franchise moved vs the group
            if b is not None and brand_n.get(b, 1) >= 2 and np.isfinite(brand_g.get(b, np.nan)):
                sibling = (brand_g[b] - g_ss) * 100.0
        rows.append(dict(name=name, kind="continuing", base=p, cur=c,
                         total=total, structural=structural, specific=specific,
                         sibling=sibling))

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["brand"] = df["name"] if dim == "brand" else df["name"].map(brand_of)
    df["store_id"] = df["name"].map({**pri.groupby("store")["store_id"].first().to_dict(), **cur.groupby("store")["store_id"].first().to_dict()}) if dim == "store" else None
    df["own_dev_pct"] = np.where(df["base"] > 0, df["specific"] / df["base"] * 100.0, np.nan)

    sig = _significance(session, filters, dimension, df)
    df = df.merge(sig, on="name", how="left")
    df["significant"] = df["significant"].fillna(False)
    df["z"] = df["z"].fillna(0.0)
    return df.sort_values("total")


# ─────────────────────────────────────────────────────────────────────────────
# Feature 5: significance: is this move outside the entity's own normal swing?
# ─────────────────────────────────────────────────────────────────────────────
def _monthly_entity_units(session, filters: dict, dimension: str) -> pd.DataFrame:
    dim_sql = {
        "store": Dealer.dealer_name,
        "brand": Sale.brand,
        "category": Sale.vehicle_category,
    }.get(dimension, Dealer.dealer_name)
    q = session.query(
        dim_sql.label("name"), Sale.year, Sale.month,
        func.coalesce(func.sum(Sale.units_sold), 0).label("units"),
    )
    if dimension == "store":
        q = q.join(Dealer, Sale.dealer_id == Dealer.dealer_id)
    q = apply_sale_filters(q, _scope(filters))          # all history, scope only
    q = q.group_by(dim_sql, Sale.year, Sale.month)
    df = pd.read_sql(q.statement, session.bind)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(dict(year=df.year, month=df.month, day=1))
    return df


def _significance(session, filters: dict, dimension: str, split: pd.DataFrame) -> pd.DataFrame:
    """For each entity, z-score its observed YoY unit move against the
    distribution of its *own* rolling-12-month YoY moves across all history.
    Falls back to a relative-outlier test when history is too short."""
    # Significance is judged on a real unit swing, not the active measure, a
    # revenue wobble from price alone shouldn't flag a store as "moving".
    hist = _monthly_entity_units(session, filters, dimension)

    recs = []
    med_abs_pct = None
    if not hist.empty:
        piv = hist.pivot_table(index="date", columns="name", values="units",
                               aggfunc="sum").sort_index().fillna(0.0)
        # drop a trailing partial month
        if len(piv) >= 14 and piv.iloc[-1].sum() < 0.55 * piv.iloc[-13:-1].sum().mean():
            piv = piv.iloc[:-1]
        roll = piv.rolling(12).sum()
        yoy = roll.diff(12).dropna(how="all")
        pct_moves = []
        for name in piv.columns:
            series = yoy[name].dropna()
            cur12 = roll[name].iloc[-1] if len(roll) else np.nan
            pri12 = roll[name].iloc[-13] if len(roll) > 12 else np.nan
            obs = (cur12 - pri12) if np.isfinite(cur12) and np.isfinite(pri12) else np.nan
            if np.isfinite(obs) and np.isfinite(pri12) and pri12 > 0:
                pct_moves.append(abs(obs / pri12))
            recs.append({"name": name, "_obs": obs, "_pri12": pri12,
                         "_mu": series.mean() if len(series) else np.nan,
                         "_sigma": series.std() if len(series) >= _MIN_YOY_POINTS else np.nan,
                         "_n": len(series)})
        med_abs_pct = float(np.median(pct_moves)) if pct_moves else None

    rows = []
    for r in recs:
        z, sig = 0.0, False
        sigma = r["_sigma"]
        if np.isfinite(sigma) and sigma >= _MIN_SIGMA and np.isfinite(r["_obs"]):
            z = (r["_obs"] - (r["_mu"] if np.isfinite(r["_mu"]) else 0.0)) / sigma
            sig = abs(z) >= _SIGNIF_Z
        elif med_abs_pct and np.isfinite(r["_obs"]) and np.isfinite(r["_pri12"]) and r["_pri12"] > 0:
            sig = abs(r["_obs"] / r["_pri12"]) >= max(1.5 * med_abs_pct, 0.10)
        rows.append({"name": r["name"], "z": float(z) if np.isfinite(z) else 0.0,
                     "significant": bool(sig)})
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=["name", "z", "significant"])


# ─────────────────────────────────────────────────────────────────────────────
# Where to look: who is behind or ahead of the group, in money
# ─────────────────────────────────────────────────────────────────────────────
WATCH_MIN_DEV_PCT = 3.0     # an entity must be at least this far (in % of its own base) from the group's pace to be worth a card
WATCH_BEHIND, WATCH_AHEAD = 3, 2


def watch_cards(split: pd.DataFrame | None, *, behind: int = WATCH_BEHIND, ahead: int = WATCH_AHEAD) -> list[dict]:
    """
    The few entities worth a look: the ones furthest behind the group's pace (by the amount they are short) and the ones furthest
    ahead. Only entities that traded in both years count, and only ones more than WATCH_MIN_DEV_PCT from the group's pace, so
    ordinary noise gets no card. `gap` is the entity's own part of its change (`specific`): what it did beyond what growing with the
    group would have given it, in units or revenue. `sibling_dev_pct` (stores only) says how the other stores of its franchise
    moved against the group, which separates "this franchise is soft" from "this store is".
    """
    if split is None or split.empty:
        return []
    cont = split[(split["kind"] == "continuing") & (split["base"] > 0)]
    if cont.empty:
        return []
    group_pct = float(cont["structural"].sum() / cont["base"].sum() * 100.0)

    def card(kind: str, r) -> dict:
        sibling = r.get("sibling")
        brand = r.get("brand")
        store_id = r.get("store_id")
        return {
            "kind": kind, "name": str(r["name"]), "brand": None if brand is None or pd.isna(brand) else str(brand),
            "store_id": None if store_id is None or pd.isna(store_id) else str(store_id),
            "base": float(r["base"]), "cur": float(r["cur"]), "total_pct": float((r["cur"] / r["base"] - 1) * 100.0),
            "group_pct": group_pct, "gap": float(r["specific"]), "own_dev_pct": float(r["own_dev_pct"]),
            "significant": bool(r["significant"]),
            "sibling_dev_pct": None if sibling is None or pd.isna(sibling) else float(sibling),
        }

    lag = cont[cont["own_dev_pct"] <= -WATCH_MIN_DEV_PCT].sort_values("specific").head(behind)
    lead = cont[cont["own_dev_pct"] >= WATCH_MIN_DEV_PCT].sort_values("specific", ascending=False).head(ahead)
    return [card("behind", r) for _, r in lag.iterrows()] + [card("ahead", r) for _, r in lead.iterrows()]
