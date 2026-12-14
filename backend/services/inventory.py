"""Inventory Intelligence: stock position, ageing, lease returns, trade-ins and vehicle placement."""
import pandas as pd

from backend.analytics import freshness
from backend.analytics import inventory_health as health
from backend.analytics import stock_plan as plan_engine
from backend.core.cache import tenant_cache
from backend.core.request_context import current_profile
from backend.db.session import session_scope
from backend.ml.vehicle_placement import recommend_alternatives
from backend.repositories import dealers as dealers_repo
from backend.repositories import inventory as inv
from backend.core.log import get_logger
from backend.services import forecasting, pricing

_log = get_logger("predictax.inventory")

DAYS_SUPPLY_HEALTHY_LOW = inv.DAYS_SUPPLY_HEALTHY_LOW
DAYS_SUPPLY_HEALTHY_HIGH = inv.DAYS_SUPPLY_HEALTHY_HIGH

__all__ = ["DAYS_SUPPLY_HEALTHY_HIGH", "DAYS_SUPPLY_HEALTHY_LOW", "aging_buckets", "alternatives", "stock_health",
           "lease_recapture", "lease_returns", "placement_reference", "snapshot", "stock_plan", "trade_in_activity",
           "trade_replacement_flow", "trend"]


@tenant_cache(ttl=600)
def snapshot(filters: dict) -> pd.DataFrame:
    with session_scope() as s:
        return inv.get_inventory_snapshot(s, filters)


@tenant_cache(ttl=600)
def trend(filters: dict) -> pd.DataFrame:
    with session_scope() as s:
        return inv.get_inventory_trend(s, filters)


@tenant_cache(ttl=600)
def lease_returns(filters: dict, months_ahead: int) -> pd.DataFrame:
    with session_scope() as s:
        return inv.get_lease_return_pipeline(s, filters, months_ahead=months_ahead)


@tenant_cache(ttl=600)
def lease_recapture(filters: dict, days_ahead: int) -> pd.DataFrame:
    with session_scope() as s:
        return inv.get_lease_maturity_recapture(s, filters, days_ahead=days_ahead)


@tenant_cache(ttl=600)
def trade_in_activity(filters: dict) -> pd.DataFrame:
    with session_scope() as s:
        return inv.get_trade_in_activity(s, filters)


@tenant_cache(ttl=600)
def trade_replacement_flow(filters: dict) -> pd.DataFrame:
    with session_scope() as s:
        return inv.get_trade_replacement_flow(s, filters)


@tenant_cache(ttl=600)
def placement_reference(filters: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(vehicle catalogue, dealer directory, substitution history) used to recommend alternatives."""
    with session_scope() as s:
        return (inv.get_vehicle_catalog(s), dealers_repo.get_dealer_directory(s),
                inv.get_substitution_history(s, filters))


def aging_buckets(snapshot_df: pd.DataFrame) -> pd.DataFrame:
    return inv.get_aging_buckets(snapshot_df)


def alternatives(target: pd.Series, catalog: pd.DataFrame, snapshot_df: pd.DataFrame, **kwargs) -> pd.DataFrame:
    """Rank in-stock substitutes for a vehicle a customer asked for (see ml.vehicle_placement)."""
    return recommend_alternatives(target, catalog, snapshot_df, **kwargs)


def stock_health(filters: dict, aged_days: int, committed: list[str] | None = None) -> dict:
    """Current stock position: the headline figures and forecast coverage. What to do about it is the stock plan's action queue."""
    if aged_days not in health.AGED_THRESHOLD_DAYS:
        aged_days = health.AGED_DEFAULT_DAYS
    raw = snapshot(filters)
    if raw.empty:
        return {"status": "no_inventory"}
    # One demand for the whole page: the Demand Forecast's, shared with the stock plan and the Overview's stock plays.
    anchor = forecast_anchor(filters)
    done: list[dict] = []
    if committed:
        # Approved actions (ids from the stock plan) are shown as carried out, so the cards and the chart agree with the plan's tables.
        positions = health.position_frame(raw)
        base = plan_engine.build_plan(positions, forecast_next_month=anchor["next_month"], id_prefix=_id_prefix(filters),
                                      assumptions=current_profile().assumptions if current_profile() else None)
        done = plan_engine.resolve_committed(base, committed)
        if done:
            raw = plan_engine.apply_commitments(positions, done)
    aligned, demand = plan_engine.align_to_forecast(raw, anchor["next_month"])
    a = _assumptions()
    snap = health.position_frame(aligned, gross_margin=a["gross_margin_pct"] / 100.0)
    months = anchor["months"] if demand["status"] == "applied" else None
    return {
        "status": "ok",
        "kpis": health.kpis(snap, aged_days, apr=a["floorplan_apr_pct"] / 100.0),
        "coverage": health.coverage(snap, months),
        "committed": len(done),
        "thresholds": list(health.AGED_THRESHOLD_DAYS),
        "demand": {**demand, "months": months},
    }


@tenant_cache(ttl=600)
def _forecast_anchor(filters: dict) -> dict:
    """Next month's units from the one measured forecast (same filters), with how it was made and how far to trust it."""
    try:
        report = forecasting.forecast(filters, target="units_sold", horizon_months=3, brand=filters.get("brand") or None,
                                      overrides=None)
        champ = report.get("champion") or {}
        months = champ.get("forecast") or report.get("forecast") or []
        accuracy = champ.get("accuracy") or {}
        shown = report.get("forecast") or months          # the rows the Demand Forecast tab draws, so the numbers match it
        path = [float(m["expected"]) for m in shown]
        return {"next_month": path[0] if path else None, "months": path, "method": champ.get("method"),
                "typical_error_pct": accuracy.get("quarter_error_pct"), "status": accuracy.get("status")}
    except Exception:  # noqa: BLE001 - the plan still works from the inventory data alone
        return {"next_month": None, "months": [], "method": None, "typical_error_pct": None, "status": "unavailable"}


def forecast_anchor(filters: dict) -> dict:
    """Next months' units from the measured forecast (the Demand Forecast tab's numbers), shared by every stock view."""
    return _forecast_anchor(filters)


def _id_prefix(filters: dict) -> str:
    """Action ids of a single store's plan are kept apart from the group's (an approval in one must not mark the other)."""
    return f"{filters['store']}:" if filters.get("store") else ""


def _assumptions() -> dict:
    profile = current_profile()
    return plan_engine.resolve_assumptions(profile.assumptions if profile else None)


def stock_plan(filters: dict, committed: list[str] | None = None) -> dict:
    """
    What to order, hold or reduce per vehicle, sized by the measured forecast and the dealer's own assumptions. `committed` are
    action ids the dealer approved: the plan is then shown as if they were carried out (see stock_plan.apply_commitments).
    """
    raw = snapshot(filters)
    if raw.empty:
        return {"status": "no_inventory"}
    anchor = _forecast_anchor(filters)
    profile = current_profile()
    positions = health.position_frame(raw)
    plan, done, before = plan_engine.build_plan_with_commitments(
        positions, committed, forecast_next_month=anchor["next_month"], id_prefix=_id_prefix(filters),
        assumptions=profile.assumptions if profile else None)
    aged_kpis = health.kpis(positions, health.AGED_DEFAULT_DAYS)
    aged = {"days": health.AGED_DEFAULT_DAYS, "units": aged_kpis["aged_units"], "capital": aged_kpis["aged_capital"],
            "burn_per_month": aged_kpis["aged_burn_per_month"], "lines": health.aged_actions(positions, health.AGED_DEFAULT_DAYS)[:5]}
    _attach_market(filters, plan, done)
    return {"status": "ok", **plan, "committed": done, "before": before, "forecast": anchor, "aged": aged,
            "freshness": freshness.data_age(raw["record_date"].max())}


def _attach_market(filters: dict, plan: dict, committed: list[dict]) -> None:
    """
    Set each stock decision beside the local market price of its model (US accounts with market data). Pricing is an add-on to the
    plan: if it is unavailable the plan is returned exactly as it was.
    """
    try:
        if not pricing.supported(current_profile()):
            return
        actions = [*(plan.get("actions") or []), *committed]
        hints = pricing.market_hints(filters, sorted({a["vehicle_id"] for a in actions if a.get("vehicle_id")}))
        for a in actions:
            hint = hints.get(a.get("vehicle_id"))
            if hint:
                a["market"] = hint
    except Exception:                       # never let the price read take the stock plan down
        _log.exception("Could not attach market prices to the stock plan")
