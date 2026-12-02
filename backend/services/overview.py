"""Executive Overview: headline KPIs, trends, breakdowns and the prescriptive plays."""
from functools import partial

import pandas as pd

from backend.analytics import decision_engine as engine
from backend.analytics import stock_plan as stock_plan_engine
from backend.db.session import with_session
from backend.repositories import sales as sales_repo
from backend.services import inventory as inventory_service
from backend.services import projection

Play = engine.Play


def _stock_view(filters: dict):
    """How the stock plays see the inventory: the same demand the Inventory page and the Demand Forecast use."""
    def view(snap):
        anchor = inventory_service.forecast_anchor(filters)
        return stock_plan_engine.align_to_forecast(snap, anchor["next_month"])[0]
    return view


@with_session
def executive_kpis(session, filters: dict) -> dict:
    return sales_repo.get_executive_kpis(session, filters)


@with_session
def monthly_revenue_trend(session, filters: dict) -> pd.DataFrame:
    return sales_repo.get_monthly_revenue_trend(session, filters)


@with_session
def sales_by_category(session, filters: dict) -> pd.DataFrame:
    return sales_repo.get_sales_by_category(session, filters)


@with_session
def sales_by_fuel_type(session, filters: dict) -> pd.DataFrame:
    return sales_repo.get_sales_by_fuel_type(session, filters)


@with_session
def sales_by_store(session, filters: dict, limit: int = 500) -> pd.DataFrame:
    return sales_repo.get_sales_by_store(session, filters, limit=limit)


@with_session
def year_end_projection(session, filters: dict) -> dict:
    projector = partial(projection.project, target="units_sold", group_scope=projection.is_group_scope(filters))
    return engine.project_year_end(session, filters, projector=projector)


@with_session
def recommended_plays(session, filters: dict, limit: int = 5) -> list[Play]:
    return engine.generate_plays(session, filters, limit=limit, projector=projection.project, snapshot_view=_stock_view(filters))


@with_session
def recommended_plays_and_notes(session, filters: dict, limit: int = 5) -> tuple[list[Play], list[dict]]:
    return engine.generate_plays_and_notes(session, filters, limit=limit, projector=projection.project, snapshot_view=_stock_view(filters))


@with_session
def gross_per_unit(session) -> float:
    """Benchmark gross per new unit for this tenant (a share of its own average selling price)."""
    return engine.bench_for(session).gross_per_unit


def project_series(series: pd.Series, months_ahead: int = 12, target: str | None = None, group_scope: bool = False) -> pd.Series:
    """The shared projection (see services/projection.py): the Monthly Plan's forecast where it applies, the same method elsewhere."""
    return projection.project(series, months_ahead, target=target, group_scope=group_scope)


def is_full_view(filters: dict) -> bool:
    return projection.is_full_view(filters)


def is_group_scope(filters: dict) -> bool:
    return projection.is_group_scope(filters)


def category_accent(category: str) -> str:
    return engine.category_accent(category)
