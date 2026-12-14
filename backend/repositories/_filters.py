"""Shared filter helpers: turn the dashboard's filter dict into SQLAlchemy predicates."""

from datetime import date

import pandas as pd

from backend.db.models import Dealer, Inventory, Sale


def shift_years(d, n):
    try:
        return d.replace(year=d.year - n)
    except ValueError:            # Feb 29 → Feb 28
        return d.replace(year=d.year - n, day=28)


def trailing_year_windows(end_date=None) -> dict:
    """
    The last 12 whole calendar months up to `end_date`, and the 12 before them. This is THE definition of "this year against
    last year" for every figure that says it (the Overview cards, the Monthly Plan's revenue story, the comparison page), so
    they cannot disagree about which months they mean.

    A month that `end_date` only partly covers is not a whole month: counting it would charge the unfilled days against this
    year as "fewer selling days". The windows then end at the last complete month, and `through` says where the data stops.
    """
    end_ts = pd.Timestamp(end_date or date.today())
    through = end_ts.date()
    if end_ts.normalize() < (end_ts.replace(day=1) + pd.offsets.MonthEnd(0)).normalize():
        end_ts = end_ts.replace(day=1) - pd.Timedelta(days=1)
    cur_end = (end_ts.replace(day=1) + pd.offsets.MonthEnd(0)).normalize()
    cur_start = (end_ts.replace(day=1) - pd.DateOffset(months=11)).normalize()
    prior_end = cur_start - pd.Timedelta(days=1)
    prior_start = (cur_start - pd.DateOffset(years=1)).normalize()
    return {
        "cur": (cur_start.date(), cur_end.date()),
        "prior": (prior_start.date(), prior_end.date()),
        "cur_label": cur_end.strftime("%b %Y"),
        "through": through,
    }


def apply_dealer_scope(query, filters: dict):
    """Apply the location/brand slice of the global filters to a Dealer query."""
    if not filters:
        return query
    if filters.get("region"):
        query = query.filter(Dealer.region == filters["region"])
    if filters.get("city"):
        query = query.filter(Dealer.city == filters["city"])
    if filters.get("brand"):
        query = query.filter(Dealer.brand == filters["brand"])
    if filters.get("store"):
        query = query.filter(Dealer.dealer_id == filters["store"])
    return query


def apply_sale_filters(query, filters: dict = None):
    """
    Helper to apply global filters to sales-related queries.
    """
    if not filters:
        return query

    if filters.get("region"):
        query = query.filter(Sale.region == filters["region"])
    if filters.get("city"):
        query = query.filter(Sale.city == filters["city"])

    if filters.get("vehicle_category"):
        query = query.filter(Sale.vehicle_category == filters["vehicle_category"])
    if filters.get("fuel_type"):
        query = query.filter(Sale.fuel_type == filters["fuel_type"])
    if filters.get("brand"):
        query = query.filter(Sale.brand == filters["brand"])
    if filters.get("financing_type"):
        query = query.filter(Sale.financing_type == filters["financing_type"])
    if filters.get("store"):
        query = query.filter(Sale.dealer_id == filters["store"])

    # Apply date filters
    if filters.get("start_date"):
        query = query.filter(Sale.sale_date >= filters["start_date"])
    if filters.get("end_date"):
        query = query.filter(Sale.sale_date <= filters["end_date"])

    return query


def apply_inventory_filters(query, filters: dict = None):
    """Apply the global sidebar filters to an inventory-rooted query."""
    if not filters:
        return query
    if filters.get("region"):
        query = query.filter(Inventory.region == filters["region"])
    if filters.get("city"):
        query = query.filter(Inventory.city == filters["city"])
    if filters.get("brand"):
        query = query.filter(Inventory.brand == filters["brand"])
    if filters.get("vehicle_category"):
        query = query.filter(Inventory.vehicle_category == filters["vehicle_category"])
    if filters.get("fuel_type"):
        query = query.filter(Inventory.fuel_type == filters["fuel_type"])
    if filters.get("store"):
        query = query.filter(Inventory.dealer_id == filters["store"])
    return query
