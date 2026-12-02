"""
Executive decision engine: turns the dealer group's own transaction and
inventory data into a ranked list of prescriptive plays, each with a modelled
dollar impact and a confidence, plus a forward 12-month landing vs. plan.

This is what makes the Executive Overview a decision tab rather than a set of
charts: BI tools show what happened; this joins a forward projection with the
current stock position, each store's own economics and plan, and turns it into
"do this, it's worth roughly X".

Deliberately NOT Prophet: the Overview tab retrains nothing and must stay
responsive, so projections here are a fast seasonal run-rate model in pandas.
The plays are rules over the group's data, not an ML model: every number on a
card is traceable to a query result and one of the benchmark constants below.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import case, func

from backend.analytics import inventory_health as health
from backend.analytics import play_text as pt
from backend.core.formatting import fmt_money, fmt_num
from backend.core.log import get_logger
from backend.db.models import Dealer, Sale
from backend.repositories._filters import apply_sale_filters, shift_years
from backend.repositories.dealers import get_dealer_performance_leaderboard
from backend.repositories.inventory import get_inventory_snapshot

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Benchmark ratios (new-vehicle retail).
#
# These are the ONLY non-data inputs to a money figure on a card. They are
# expressed as shares of the tenant's OWN average selling price, so the same
# engine yields sensible amounts in any currency; a dealer replaces them with
# actual gross / F&I once that data is connected (see DEALER_INTEGRATION_REQUIREMENTS).
# Front-end gross on new cars is structurally thin (list-price discounting,
# fleet terms), so the back end (finance, lease, insurance, warranty) carries
# a proportionally large share of a deal's profit.
# ─────────────────────────────────────────────────────────────────────────────
GROSS_PCT_OF_ASP = 0.051        # blended front-end + F&I gross per new unit
FNI_PCT_OF_ASP = 0.030          # incremental F&I gross on one more financed deal
NOISE_FLOOR_PCT_OF_ASP = 0.108  # ~two cars' worth of gross; smaller plays are dropped
RECOVERABLE_SHARE = 0.5        # share of an identified gap realistically closable
TURN_ON_TRANSFER = 0.6        # prob. a transferred unit actually sells in 60d


@dataclass(frozen=True)
class Bench:
    gross_per_unit: float
    fni_per_deal: float
    noise_floor: float


def bench_for(session) -> Bench:
    asp = session.query(func.avg(Sale.selling_price)).scalar() or 0.0
    return Bench(asp * GROSS_PCT_OF_ASP, asp * FNI_PCT_OF_ASP, asp * NOISE_FLOOR_PCT_OF_ASP)


_CONF_WEIGHT = {"High": 1.0, "Medium": 0.65, "Low": 0.4}


@dataclass
class Play:
    category: str            # Allocation | Target | Margin | Inventory | F&I
    title: str               # the action, imperative
    detail: str              # one or two sentences with the specific numbers
    impact_amt: float        # modelled gross impact / gross at stake
    horizon: str             # e.g. "next 60 days"
    confidence: str          # High | Medium | Low
    store: str | None = None
    tags: list = field(default_factory=list)
    scenario: str = ""       # the catalog entry this play was written from (see play_text.py)
    direction: str = ""      # "out" money going out | "missing" income not coming in | "unlock" income to earn
    money: str = ""          # one plain sentence on the money: how much, which way, over what time
    why: str = ""            # one short sentence on why, with the evidence

    @property
    def rank_score(self) -> float:
        return self.impact_amt * _CONF_WEIGHT.get(self.confidence, 0.5)


_CATEGORY_ACCENT = {
    "Allocation": "#6366f1",
    "Target": "#f59e0b",
    "Margin": "#ef4444",
    "Inventory": "#06b6d4",
    "F&I": "#10b981",
    "Velocity": "#a855f7",
    "Demand": "#ec4899",
}


def category_accent(category: str) -> str:
    return _CATEGORY_ACCENT.get(category, "#6366f1")


# ─────────────────────────────────────────────────────────────────────────────
# Fast seasonal projection
# ─────────────────────────────────────────────────────────────────────────────
def _monthly_units(session, filters: dict, by_store: bool = False) -> pd.DataFrame:
    """Booked units per calendar month (optionally per store) over ALL history,
    the sidebar date window is ignored so the seasonal shape is stable."""
    tf = {k: v for k, v in (filters or {}).items()
          if k not in ("start_date", "end_date")}
    cols = [Sale.year, Sale.month]
    if by_store:
        cols = [Sale.dealer_id] + cols
    q = session.query(*cols, func.sum(Sale.units_sold).label("units"))
    q = apply_sale_filters(q, tf).group_by(*cols)
    df = pd.read_sql(q.statement, session.bind)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(dict(year=df.year, month=df.month, day=1))
    return df.sort_values("date")


def project_series(s: pd.Series, months_ahead: int = 12) -> pd.Series:
    """s: monthly values indexed by month-start Timestamp, sorted ascending.
    Returns a Series of `months_ahead` future months (seasonal run-rate)."""
    s = s.astype(float).sort_index()
    # drop a trailing partial month (common: data ends mid-month)
    if len(s) >= 2 and s.iloc[-1] < 0.55 * s.iloc[-13:-1].mean():
        s = s.iloc[:-1]
    if len(s) < 6:
        base = s.mean() if len(s) else 0.0
        idx = pd.date_range(s.index[-1] + pd.offsets.MonthBegin(1) if len(s) else pd.Timestamp.today(),
                            periods=months_ahead, freq="MS")
        return pd.Series(base, index=idx)

    hist = s.tail(36)
    by_month = hist.groupby(hist.index.month).mean()
    seas = (by_month / hist.mean()).reindex(range(1, 13)).fillna(1.0)

    deseason = s / s.index.month.map(seas)
    level = deseason.tail(6).mean()
    mom = deseason.tail(13).pct_change().tail(12).median()
    drift = float(np.clip(mom if np.isfinite(mom) else 0.0, -0.025, 0.025))

    future_idx = pd.date_range(s.index[-1] + pd.offsets.MonthBegin(1),
                               periods=months_ahead, freq="MS")
    out = []
    for i, ts in enumerate(future_idx, start=1):
        out.append(max(level * (1 + drift) ** i * seas.get(ts.month, 1.0), 0.0))
    return pd.Series(out, index=future_idx)


def _annual_target(session, filters: dict) -> int:
    q = session.query(func.coalesce(func.sum(Dealer.annual_target_units), 0))
    f = filters or {}
    if f.get("region"):
        q = q.filter(Dealer.region == f["region"])
    if f.get("city"):
        q = q.filter(Dealer.city == f["city"])
    if f.get("brand"):
        q = q.filter(Dealer.brand == f["brand"])
    return int(q.scalar() or 0)


def project_year_end(session, filters: dict, projector=None) -> dict:
    """Forward 12-month projection for the in-scope group vs. the sum of the
    stores' own annual unit targets."""
    m = _monthly_units(session, filters)
    if m.empty:
        return {}
    s = m.set_index("date")["units"]
    proj = (projector or project_series)(s, 12)

    n_stores = session.query(func.count(Dealer.dealer_id))
    f = filters or {}
    if f.get("region"):
        n_stores = n_stores.filter(Dealer.region == f["region"])
    if f.get("city"):
        n_stores = n_stores.filter(Dealer.city == f["city"])
    if f.get("brand"):
        n_stores = n_stores.filter(Dealer.brand == f["brand"])
    n_stores = int(n_stores.scalar() or 1)

    target = _annual_target(session, filters)
    proj_units = float(proj.sum())
    attainment = (100.0 * proj_units / target) if target else None
    gap = (target - proj_units) if target else 0.0
    ttm = float(s[s.index > pd.Timestamp(shift_years(s.index.max().date(), 1))].sum())

    # tidy history for the chart (last 18 months of complete data)
    hist = s.copy()
    if len(hist) >= 2 and hist.iloc[-1] < 0.55 * hist.iloc[-13:-1].mean():
        hist = hist.iloc[:-1]
    hist = hist.tail(18)

    return {
        "history": hist,
        "projection": proj,
        "projected_12m_units": proj_units,
        "annual_target": target,
        "attainment_pct": attainment,
        "unit_gap": gap,                       # +ve = short of plan
        "gap_per_store_month": (gap / n_stores / 12) if n_stores else 0.0,
        "ttm_units": ttm,
        "n_stores": n_stores,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Play generators
# ─────────────────────────────────────────────────────────────────────────────
def _play_allocation(snap: pd.DataFrame, bm: Bench) -> list[Play]:
    if snap.empty:
        return []
    g = snap.assign(daily=snap["demand_forecast_30d"].clip(lower=0) / 30.0)
    grp = g.groupby(["dealer_name", "vehicle_category"]).agg(
        stock=("current_stock", "sum"), daily=("daily", "sum")
    ).reset_index()
    grp = grp[grp["daily"] > 0.08]
    grp["dos"] = (grp["stock"] / grp["daily"]).round(0)

    HEALTHY = 45.0
    plays: list[Play] = []
    for cat, sub in grp.groupby("vehicle_category"):
        surplus = sub[sub["dos"] > 78].sort_values("dos", ascending=False)
        deficit = sub[sub["dos"] < 32].sort_values("dos")
        if surplus.empty or deficit.empty:
            continue
        sup, defc = surplus.iloc[0], deficit.iloc[0]
        movable = int(min(
            max(sup["stock"] - sup["daily"] * (HEALTHY + 15), 0),
            max(defc["daily"] * HEALTHY - defc["stock"], 0),
        ))
        if movable < 4:
            continue
        tight = defc["dos"] < 18
        impact = movable * bm.gross_per_unit * TURN_ON_TRANSFER
        scenario = "allocation.transfer_tight" if tight else "allocation.transfer"
        text = pt.render(scenario, amount=fmt_money(impact), movable=fmt_num(movable), cat=cat.lower(), to_store=defc["dealer_name"],
                         to_dos=fmt_num(defc["dos"]), from_store=sup["dealer_name"], from_dos=fmt_num(sup["dos"]))
        plays.append(Play(
            category="Allocation",
            title=text["title"],
            detail=text["detail"],
            impact_amt=impact,
            horizon=pt.horizon("next_60_days"),
            confidence="High" if tight and sup["dos"] > 95 else "Medium",
            store=defc["dealer_name"],
            tags=[cat, "inventory transfer"],
            scenario=scenario,
            direction=pt.DIRECTION[scenario], money=text["money"], why=text["why"],
        ))
    return plays


def _play_targets(session, filters: dict, scorecard: pd.DataFrame, bm: Bench) -> list[Play]:
    """Flag a store only when BOTH signals agree, its trailing-12-month
    attainment is already behind AND its last-90-day run-rate says it stays
    behind. One noisy quarter on a low-volume store doesn't trigger a play."""
    if scorecard.empty:
        return []
    tf = {k: v for k, v in (filters or {}).items()
          if k not in ("start_date", "end_date")}
    end = (filters or {}).get("end_date") or session.query(func.max(Sale.sale_date)).scalar() or date.today()
    q = session.query(Sale.dealer_id, func.sum(Sale.units_sold).label("u90"))
    q = apply_sale_filters(q, tf).filter(
        Sale.sale_date > end - pd.Timedelta(days=90), Sale.sale_date <= end
    ).group_by(Sale.dealer_id)
    pace90 = dict(pd.read_sql(q.statement, session.bind).itertuples(index=False, name=None))

    d = scorecard.copy()
    d["target"] = d["annual_target_units"].fillna(0)
    d["pace_units"] = (d["dealer_id"].map(pace90).fillna(0) * (365.0 / 90.0))
    d["pace_pct"] = np.where(d["target"] > 0, 100.0 * d["pace_units"] / d["target"], np.nan)
    d = d[d["target"] >= 250]

    plays: list[Play] = []
    behind = d[(d["attainment_pct"] < 92) & (d["pace_pct"] < 88)].sort_values("pace_pct")
    for _, r in behind.head(2).iterrows():
        gap = r["target"] - r["pace_units"]
        strong = r["attainment_pct"] < 85 and r["pace_pct"] < 82 and r["ttm_units"] > 500
        impact = gap * bm.gross_per_unit
        text = pt.render("targets.behind", amount=fmt_money(impact), store=r["dealer_name"], attainment=fmt_num(r["attainment_pct"]),
                         target=fmt_num(r["target"]), pace=fmt_num(r["pace_units"]), per_month=fmt_num(gap / 12))
        plays.append(Play(
            category="Target",
            title=text["title"],
            detail=text["detail"],
            impact_amt=impact,
            horizon=pt.horizon("plan_year"),
            confidence="High" if strong else "Medium",
            store=r["dealer_name"],
            tags=["pace to plan"],
            scenario="targets.behind",
            direction=pt.DIRECTION["targets.behind"], money=text["money"], why=text["why"],
        ))
    ahead = d[(d["attainment_pct"] > 108) & (d["pace_pct"] > 110)].sort_values("pace_pct", ascending=False)
    if not ahead.empty:
        r = ahead.iloc[0]
        surplus = r["pace_units"] - r["target"]
        impact = surplus * bm.gross_per_unit * 0.5
        text = pt.render("targets.ahead", amount=fmt_money(impact), store=r["dealer_name"], surplus=fmt_num(surplus), attainment=fmt_num(r["attainment_pct"]),
                         pace=fmt_num(r["pace_units"]), target=fmt_num(r["target"]))
        plays.append(Play(
            category="Target",
            title=text["title"],
            detail=text["detail"],
            impact_amt=impact,
            horizon=pt.horizon("plan_year"),
            confidence="Medium",
            store=r["dealer_name"],
            tags=["capacity", "allocation"],
            scenario="targets.ahead",
            direction=pt.DIRECTION["targets.ahead"], money=text["money"], why=text["why"],
        ))
    return plays


def _play_margin(session, filters: dict, scorecard: pd.DataFrame) -> list[Play]:
    tf = {k: v for k, v in (filters or {}).items()
          if k not in ("start_date", "end_date")}
    end = (filters or {}).get("end_date") or session.query(func.max(Sale.sale_date)).scalar() or date.today()
    q = session.query(
        Sale.dealer_id, Sale.vehicle_category,
        func.sum(Sale.units_sold).label("units"),
        func.sum(
            Sale.discount_pct / 100.0 * Sale.base_price
            + func.coalesce(Sale.trade_in_over_allowance, 0)
            + func.coalesce(Sale.trade_bonus, 0)
        ).label("concession"),
    )
    q = apply_sale_filters(q, tf).filter(
        Sale.sale_date > shift_years(end, 1), Sale.sale_date <= end
    ).group_by(Sale.dealer_id, Sale.vehicle_category)
    df = pd.read_sql(q.statement, session.bind)
    if df.empty:
        return []
    df["per_unit"] = df["concession"] / df["units"].clip(lower=1)

    grp_cat = df.groupby("vehicle_category").apply(
        lambda x: x["concession"].sum() / max(x["units"].sum(), 1)
    ).to_dict()
    name = dict(zip(scorecard["dealer_id"], scorecard["dealer_name"]))

    plays: list[Play] = []
    rows = []
    for did, sub in df.groupby("dealer_id"):
        units = sub["units"].sum()
        if units < 120:
            continue
        expected = sum(grp_cat.get(c, 0) * u for c, u in zip(sub["vehicle_category"], sub["units"])) / units
        actual = sub["concession"].sum() / units
        rows.append((did, name.get(did, did), units, actual - expected))
    for _did, nm, units, excess in sorted(rows, key=lambda r: -r[3])[:2]:
        if excess < 600:
            continue
        annual = excess * units
        impact = annual * RECOVERABLE_SHARE
        text = pt.render("margin.discounting", amount=fmt_money(impact), store=nm, excess=fmt_money(excess, compact=False), annual=fmt_money(annual, compact=False))
        plays.append(Play(
            category="Margin",
            title=text["title"],
            detail=text["detail"],
            impact_amt=impact,
            horizon=pt.horizon("ongoing"),
            confidence="High" if excess > 1200 and units > 250 else "Medium",
            store=nm,
            tags=["true concession", "desk process"],
            scenario="margin.discounting",
            direction=pt.DIRECTION["margin.discounting"], money=text["money"], why=text["why"],
        ))
    return plays


def aged_by_store(snap: pd.DataFrame, aged_days: int = 90) -> pd.DataFrame:
    """
    Stock older than `aged_days`, per store, on the SAME definitions the Inventory page uses so the two never disagree:
    capital is valued at invoice cost (not list price), and the cost of holding is the line's monthly holding cost (its per-car
    daily rate times the cars, times 30) shown here per day. Columns: dealer_name, units, value, monthly_hold, daily_hold.
    """
    aged = snap[snap["days_in_stock"] > aged_days]
    if aged.empty:
        return pd.DataFrame(columns=["dealer_name", "units", "value", "monthly_hold", "daily_hold"])
    grp = aged.groupby("dealer_name").agg(
        units=("current_stock", "sum"),
        value=("inventory_value_amt", "sum"),
        monthly_hold=("estimated_holding_cost", "sum"),
    ).reset_index()
    grp["value"] = grp["value"] * health.INVOICE_COST_FACTOR
    grp["daily_hold"] = grp["monthly_hold"] / 30.0
    return grp.sort_values("value", ascending=False)


def _play_aged_inventory(snap: pd.DataFrame) -> list[Play]:
    if snap.empty or "days_in_stock" not in snap.columns:
        return []
    grp = aged_by_store(snap)
    if grp.empty:
        return []

    plays: list[Play] = []
    for _, r in grp.iterrows():
        if r["value"] < 400_000 and r["units"] < 20:
            continue
        # ~6% of an aged unit's value erodes each quarter it sits: floorplan
        # interest plus the deeper markdown it takes to finally move.
        impact = r["value"] * 0.06 + r["daily_hold"] * 90
        text = pt.render("inventory.aged", amount=fmt_money(impact), store=r["dealer_name"], value=fmt_money(r["value"], compact=False),
                         units=fmt_num(int(r["units"])), daily=fmt_money(r["daily_hold"], compact=False))
        plays.append(Play(
            category="Inventory",
            title=text["title"],
            detail=text["detail"],
            impact_amt=impact,
            horizon=pt.horizon("next_90_days"),
            confidence="High",
            store=r["dealer_name"],
            tags=["aged units", "floorplan"],
            scenario="inventory.aged",
            direction=pt.DIRECTION["inventory.aged"], money=text["money"], why=text["why"],
        ))
        if len(plays) >= 2:
            break
    return plays


def _play_fni(session, filters: dict, scorecard: pd.DataFrame, bm: Bench) -> list[Play]:
    tf = {k: v for k, v in (filters or {}).items()
          if k not in ("start_date", "end_date")}
    end = (filters or {}).get("end_date") or session.query(func.max(Sale.sale_date)).scalar() or date.today()
    q = session.query(
        Sale.dealer_id,
        func.sum(Sale.units_sold).label("units"),
        func.sum(case((Sale.financing_type == "Cash", 0), else_=Sale.units_sold)).label("noncash"),
    )
    q = apply_sale_filters(q, tf).filter(
        Sale.sale_date > shift_years(end, 1), Sale.sale_date <= end
    ).group_by(Sale.dealer_id)
    df = pd.read_sql(q.statement, session.bind)
    if df.empty:
        return []
    df = df[df["units"] >= 250].copy()
    if df.empty:
        return []
    df["pen"] = 100.0 * df["noncash"] / df["units"]
    median = df["pen"].median()
    name = dict(zip(scorecard["dealer_id"], scorecard["dealer_name"]))

    plays: list[Play] = []
    for _, r in df.sort_values("pen").head(1).iterrows():
        gap = median - r["pen"]
        if gap < 5:
            continue
        deals = (gap / 2 / 100) * r["units"]
        store_name = name.get(r["dealer_id"], r["dealer_id"])
        impact = deals * bm.fni_per_deal
        text = pt.render("fni.low_penetration", amount=fmt_money(impact), store=store_name, gap=fmt_num(gap), pen=fmt_num(r["pen"]), median=fmt_num(median),
                         deals=fmt_num(deals), per_deal=fmt_money(bm.fni_per_deal, compact=False))
        plays.append(Play(
            category="F&I",
            title=text["title"],
            detail=text["detail"],
            impact_amt=impact,
            horizon=pt.horizon("next_12_months"),
            confidence="Medium",
            store=store_name,
            tags=["F&I penetration", "desk process"],
            scenario="fni.low_penetration",
            direction=pt.DIRECTION["fni.low_penetration"], money=text["money"], why=text["why"],
        ))
    return plays


# Closing speed -> money is an ASSUMPTION, not a measurement: the data records customers who bought, never those who left. The
# rule of thumb is that each extra day of delay costs 1/VELOCITY_DAYS_PER_FULL_LOSS of a store's yearly sales, up to a ceiling.
# When the delay is so long that the ceiling is reached, the figure would just be the ceiling itself, so no amount is shown (the
# days-to-close figure stays visible on Store Performance, and a note says the amount was withheld).
VELOCITY_DAYS_PER_FULL_LOSS = 60.0
VELOCITY_MAX_SHARE = 0.15
VELOCITY_MIN_STORE_UNITS = 150
VELOCITY_MIN_STORES = 5
VELOCITY_MIN_EXTRA_DAYS = 6


def _velocity_gap(scorecard: pd.DataFrame):
    """(slowest comparable store, group median days, extra days) or None when no store is meaningfully slower."""
    if scorecard.empty or "avg_days_to_close" not in scorecard.columns:
        return None
    d = scorecard.dropna(subset=["avg_days_to_close"]).copy()
    d = d[d["units_sold"] >= VELOCITY_MIN_STORE_UNITS]
    if len(d) < VELOCITY_MIN_STORES:
        return None
    med = d["avg_days_to_close"].median()
    worst = d.sort_values("avg_days_to_close", ascending=False).iloc[0]
    extra = worst["avg_days_to_close"] - med
    if extra < VELOCITY_MIN_EXTRA_DAYS:
        return None
    return worst, med, extra


def velocity_withheld(scorecard: pd.DataFrame) -> bool:
    """A store is clearly slower, but the delay is past the point where the money estimate means anything."""
    gap = _velocity_gap(scorecard)
    return bool(gap and gap[2] / VELOCITY_DAYS_PER_FULL_LOSS > VELOCITY_MAX_SHARE)


def _play_velocity(scorecard: pd.DataFrame, bm: Bench) -> list[Play]:
    """A store whose deals take longer to close than the group: a possible cost, stated as such, with its assumption."""
    gap = _velocity_gap(scorecard)
    if gap is None:
        return []
    worst, med, extra = gap
    share = extra / VELOCITY_DAYS_PER_FULL_LOSS
    if share > VELOCITY_MAX_SHARE:
        return []
    lost = worst["ttm_units"] * share
    impact = lost * bm.gross_per_unit * RECOVERABLE_SHARE
    text = pt.render("velocity.slow_close", amount=fmt_money(impact), store=worst["dealer_name"], extra=fmt_num(extra),
                     days=fmt_num(worst["avg_days_to_close"]), median=fmt_num(med), lost=fmt_num(lost),
                     per_day=fmt_num(100.0 / VELOCITY_DAYS_PER_FULL_LOSS, 1), cap=fmt_num(VELOCITY_MAX_SHARE * 100))
    return [Play(
        category="Velocity",
        title=text["title"],
        detail=text["detail"],
        impact_amt=impact,
        horizon=pt.horizon("ongoing"),
        confidence="Low",                                  # an assumed link, never better than low
        store=worst["dealer_name"],
        tags=["lead-to-close", "BDC"],
        scenario="velocity.slow_close",
        direction=pt.DIRECTION["velocity.slow_close"], money=text["money"], why=text["why"],
    )]


def _play_category_momentum(session, filters: dict, snap: pd.DataFrame, bm: Bench, projector=None) -> list[Play]:
    """A segment the group's demand is projected to fall in while it is still
    carrying a full lot of it: cut orders or move the metal with incentive."""
    tf = {k: v for k, v in (filters or {}).items()
          if k not in ("start_date", "end_date")}
    q = session.query(
        Sale.year, Sale.month, Sale.vehicle_category,
        func.sum(Sale.units_sold).label("units"),
    )
    q = apply_sale_filters(q, tf).group_by(Sale.year, Sale.month, Sale.vehicle_category)
    m = pd.read_sql(q.statement, session.bind)
    if m.empty:
        return []
    m["date"] = pd.to_datetime(dict(year=m.year, month=m.month, day=1))

    dos_by_cat = {}
    if not snap.empty:
        g = snap.assign(daily=snap["demand_forecast_30d"].clip(lower=0) / 30.0)
        gc = g.groupby("vehicle_category").agg(stock=("current_stock", "sum"),
                                               daily=("daily", "sum"))
        dos_by_cat = (gc["stock"] / gc["daily"].replace(0, np.nan)).to_dict()

    plays: list[Play] = []
    for cat, sub in m.groupby("vehicle_category"):
        s = sub.sort_values("date").set_index("date")["units"]
        if s.tail(12).sum() < 200:
            continue
        proj = (projector or project_series)(s, 12).sum()
        recent = s.tail(12).sum()
        change = (proj / recent - 1) * 100 if recent else 0
        dos = dos_by_cat.get(cat, 0)
        if change < -8 and dos > 55:
            impact = recent * (abs(change) / 100) * bm.gross_per_unit * 0.4
            text = pt.render("demand.falling_high_stock", amount=fmt_money(impact), cat=cat, cat_lower=cat.lower(), change=fmt_num(abs(change)), dos=fmt_num(dos))
            plays.append(Play(
                category="Demand",
                title=text["title"],
                detail=text["detail"],
                impact_amt=impact,
                horizon=pt.horizon("next_two_quarters"),
                confidence="Medium",
                store=None,
                tags=[cat, "order planning"],
                scenario="demand.falling_high_stock",
                direction=pt.DIRECTION["demand.falling_high_stock"], money=text["money"], why=text["why"],
            ))
        elif change > 8 and 0 < dos < 30:
            impact = recent * (change / 100) * bm.gross_per_unit * 0.4
            text = pt.render("demand.rising_low_stock", amount=fmt_money(impact), cat=cat, cat_lower=cat.lower(), change=fmt_num(change), dos=fmt_num(dos))
            plays.append(Play(
                category="Demand",
                title=text["title"],
                detail=text["detail"],
                impact_amt=impact,
                horizon=pt.horizon("next_two_quarters"),
                confidence="Medium",
                store=None,
                tags=[cat, "order planning"],
                scenario="demand.rising_low_stock",
                direction=pt.DIRECTION["demand.rising_low_stock"], money=text["money"], why=text["why"],
            ))
    return plays


def generate_plays(session, filters: dict, limit: int = 5, projector=None, snapshot_view=None) -> list[Play]:
    """Run every generator, rank by (impact x confidence), return the top `limit`."""
    return generate_plays_and_notes(session, filters, limit=limit, projector=projector, snapshot_view=snapshot_view)[0]


def generate_plays_and_notes(session, filters: dict, limit: int = 5, projector=None, snapshot_view=None) -> tuple[list[Play], list[dict]]:
    """
    The top plays plus the notes that go with them: which checks could not run (no stock data, no targets, one store, short
    history) and, when nothing fired, whether that means "nothing stands out". An empty result is never a silent blank.
    """
    snap = get_inventory_snapshot(session, filters)
    if snapshot_view is not None and not snap.empty:
        snap = snapshot_view(snap)          # put the stock's demand on the Demand Forecast's footing (services decides how)
    scorecard = get_dealer_performance_leaderboard(session, filters)
    bm = bench_for(session)

    plays: list[Play] = []
    for gen in (
        lambda: _play_allocation(snap, bm),
        lambda: _play_targets(session, filters, scorecard, bm),
        lambda: _play_margin(session, filters, scorecard),
        lambda: _play_aged_inventory(snap),
        lambda: _play_fni(session, filters, scorecard, bm),
        lambda: _play_velocity(scorecard, bm),
        lambda: _play_category_momentum(session, filters, snap, bm, projector),
    ):
        try:
            plays.extend(gen())
        except Exception:  # noqa: BLE001 - one failing play must not hide the others
            log.warning("Play generator failed", exc_info=True)
            continue

    # An executive brief shouldn't carry sub-scale items next to six-figure ones.
    # Noise floor: about two cars' worth of gross at this tenant's average price.
    plays = [p for p in plays if p.impact_amt >= bm.noise_floor] or plays

    plays.sort(key=lambda p: p.rank_score, reverse=True)

    # One play per store: the single biggest thing to fix there, then the
    # strongest of those across the network. With 24 rooftops this naturally
    # spreads across problem types without forcing it.
    best_per_store: dict[str, Play] = {}
    for p in plays:
        k = p.store or p.title
        if k not in best_per_store:
            best_per_store[k] = p
    ranked = sorted(best_per_store.values(), key=lambda p: p.rank_score, reverse=True)[:limit]

    try:
        history = _monthly_units(session, filters)
        months = int(history["date"].nunique()) if not history.empty else 0
        keys = pt.coverage_notes(has_stock=not snap.empty, scorecard=scorecard, history_months=months, plays_found=len(ranked),
                              velocity_withheld=velocity_withheld(scorecard))
    except Exception:  # noqa: BLE001 - notes are an extra; never lose the plays over them
        log.warning("Coverage notes failed", exc_info=True)
        keys = []
    return ranked, [{"key": k, "text": pt.note(k)} for k in keys]
