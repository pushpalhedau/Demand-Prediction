"""Price comparison data: our own price and stock position per model, and the stored competitor listings."""
from __future__ import annotations

import datetime as dt

import pandas as pd
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from backend.db.models import Inventory, MarketListing, PriceScrapeRun, Sale, Vehicle
from backend.repositories._filters import apply_inventory_filters, apply_sale_filters

WINDOW_DAYS = 90          # how far back "our price" looks, counted from the tenant's latest sale


def our_position(session: Session, filters: dict) -> pd.DataFrame:
    """
    One row per brand/model: units sold, our average selling price and MSRP (both unit-weighted) over the last
    90 days of sales, plus the current stock picture (days on lot, overstock share, days of supply).
    """
    last = session.query(func.max(Sale.sale_date)).scalar()
    if last is None:
        return pd.DataFrame()
    scoped = {**filters, "start_date": last - dt.timedelta(days=WINDOW_DAYS), "end_date": last}
    units = func.sum(Sale.units_sold)
    sales = apply_sale_filters(
        session.query(
            Sale.brand, Sale.model,
            units.label("units"),
            (func.sum(Sale.selling_price * Sale.units_sold) / func.nullif(units, 0)).label("our_price"),
            (func.sum(Sale.base_price * Sale.units_sold) / func.nullif(units, 0)).label("msrp"),
        ).filter(Sale.brand.isnot(None), Sale.model.isnot(None)), scoped,
    ).group_by(Sale.brand, Sale.model)
    df = pd.read_sql(sales.statement, session.bind)
    if df.empty:
        return df

    latest = session.query(func.max(Inventory.record_date)).scalar()
    stock_df = pd.DataFrame()
    if latest is not None:
        stock = func.sum(Inventory.current_stock)
        q = apply_inventory_filters(
            session.query(
                Inventory.brand, Inventory.model,
                stock.label("stock"),
                (func.sum(Inventory.days_in_stock * Inventory.current_stock) / func.nullif(stock, 0)).label("days_in_stock"),
                (func.sum(case((Inventory.overstock_flag.is_(True), Inventory.current_stock), else_=0))
                 / func.nullif(stock, 0)).label("overstock_share"),
                func.sum(Inventory.units_sold_last_30d).label("sold_30d"),
            ).filter(Inventory.record_date == latest), filters,
        ).group_by(Inventory.brand, Inventory.model)
        stock_df = pd.read_sql(q.statement, session.bind)
    df = df.merge(stock_df, on=["brand", "model"], how="left") if not stock_df.empty else df.assign(
        stock=None, days_in_stock=None, overstock_share=None, sold_30d=None)
    sold = df["sold_30d"].astype(float)
    df["days_of_supply"] = (df["stock"].astype(float) / sold.where(sold > 0) * 30).round(0)
    return df.sort_values("units", ascending=False).reset_index(drop=True)


def top_region(session: Session, brand: str, model: str) -> tuple[str | None, str | None]:
    """The state and city where we sell the most of this model, to anchor the competitor search."""
    last = session.query(func.max(Sale.sale_date)).scalar()
    if last is None:
        return None, None
    since = last - dt.timedelta(days=WINDOW_DAYS)
    base = session.query(Sale).filter(Sale.brand == brand, Sale.model == model, Sale.sale_date >= since)
    region = (base.with_entities(Sale.region, func.sum(Sale.units_sold).label("u")).filter(Sale.region.isnot(None))
              .group_by(Sale.region).order_by(func.sum(Sale.units_sold).desc()).first())
    if not region:
        return None, None
    city = (base.with_entities(Sale.city, func.sum(Sale.units_sold).label("u")).filter(Sale.region == region[0])
            .filter(Sale.city.isnot(None)).group_by(Sale.city).order_by(func.sum(Sale.units_sold).desc()).first())
    return region[0], (city[0] if city else None)


def catalog_models(session: Session, brand: str) -> list[str]:
    """Every model name we sell under this brand (used to stop 'F-150' matching 'F-150 Lightning')."""
    rows = session.query(Sale.model).filter(Sale.brand == brand).distinct().all()
    return [r[0] for r in rows if r[0]]


def latest_run(session: Session, brand: str, model: str) -> PriceScrapeRun | None:
    return (session.query(PriceScrapeRun).filter(PriceScrapeRun.brand == brand, PriceScrapeRun.model == model)
            .order_by(PriceScrapeRun.created_at.desc()).first())


def add_run(session: Session, **fields) -> PriceScrapeRun:
    run = PriceScrapeRun(**fields)
    session.add(run)
    session.flush()
    return run


def upsert_listings(session: Session, run_id: int, brand: str, model: str, listings: list[dict], now: dt.datetime) -> int:
    """Insert new listings and refresh the ones seen again. Returns how many were not seen before."""
    existing = {r.fingerprint: r for r in session.query(MarketListing).filter(
        MarketListing.brand == brand, MarketListing.model == model)}
    new = 0
    for item in listings:
        row = existing.get(item["fingerprint"])
        if row is None:
            session.add(MarketListing(run_id=run_id, condition="new", first_seen=now, last_seen=now, active=True, **item))
            new += 1
        else:
            for key in ("url", "trim", "year", "mileage", "dealer_name", "location", "region"):
                setattr(row, key, item.get(key))
            row.run_id, row.last_seen, row.active = run_id, now, True
    return new


def mark_unseen_inactive(session: Session, brand: str, model: str, run_id: int) -> int:
    """After a good run, listings that did not come back are treated as gone (sold or pulled): an estimate only."""
    return (session.query(MarketListing)
            .filter(MarketListing.brand == brand, MarketListing.model == model, MarketListing.active.is_(True),
                    MarketListing.run_id != run_id)
            .update({MarketListing.active: False}, synchronize_session=False))


def listings_frame(session: Session, *, brand: str | None = None, model: str | None = None,
                   region: str | None = None, active: bool | None = True, since: dt.datetime | None = None) -> pd.DataFrame:
    q = session.query(MarketListing)
    if brand:
        q = q.filter(MarketListing.brand == brand)
    if model:
        q = q.filter(MarketListing.model == model)
    if region:
        q = q.filter(MarketListing.region == region)
    if active is not None:
        q = q.filter(MarketListing.active.is_(active))
    if since:
        q = q.filter(MarketListing.last_seen >= since)
    return pd.read_sql(q.order_by(MarketListing.price).statement, session.bind)


def delisted_counts(session: Session, since: dt.datetime) -> dict[tuple[str, str], int]:
    rows = (session.query(MarketListing.brand, MarketListing.model, func.count())
            .filter(MarketListing.active.is_(False), MarketListing.last_seen >= since)
            .group_by(MarketListing.brand, MarketListing.model).all())
    return {(b, m): n for b, m, n in rows}


def runs_frame(session: Session, since: dt.datetime) -> pd.DataFrame:
    q = session.query(PriceScrapeRun).filter(PriceScrapeRun.created_at >= since).order_by(PriceScrapeRun.created_at.desc())
    return pd.read_sql(q.statement, session.bind)


def vehicle_models(session: Session, vehicle_ids: list[str]) -> dict[str, tuple[str, str]]:
    """vehicle_id -> (brand, model), so a stock action on one vehicle can be set against its model's market price."""
    if not vehicle_ids:
        return {}
    rows = session.query(Vehicle.vehicle_id, Vehicle.brand, Vehicle.model).filter(Vehicle.vehicle_id.in_(set(vehicle_ids))).all()
    return {v: (b, m) for v, b, m in rows if b and m}
