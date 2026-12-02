"""
One demand for the whole Inventory page: the Demand Forecast's. The aligned stock view, the KPI cards, the coverage chart and the stock
plan must all describe the same demand, so the page can be shown next to the Demand Forecast tab without a number disagreeing.
"""
import pandas as pd
import pytest

from backend.analytics import inventory_health as health
from backend.analytics import stock_plan as sp


def _raw(rows):
    base = {"dealer_id": "D1", "dealer_name": "Store 1", "brand": "Acme", "model": "Roadster", "variant": "LX", "region": "R",
            "current_stock": 0, "transit_stock": 0, "units_ordered": 0, "demand_forecast_30d": 0, "units_sold_last_30d": 0,
            "reorder_point": 0, "price": 30000.0, "supplier_lead_time_days": 30, "stockout_risk_score": 0.0, "days_in_stock": 10,
            "reorder_needed": False, "estimated_holding_cost": 0.0}
    return pd.DataFrame([{**base, **r} for r in rows])


def _lines():
    return _raw([{"vehicle_id": "V1", "current_stock": 40, "demand_forecast_30d": 30, "model": "A"},
                 {"vehicle_id": "V2", "current_stock": 20, "demand_forecast_30d": 10, "model": "B"}])      # data says 40 a month


# ── the aligned snapshot ─────────────────────────────────────────────────────────────────────────────────────────
def test_the_aligned_demand_adds_up_to_the_forecast_and_keeps_each_lines_share():
    out, info = sp.align_to_forecast(_lines(), 60.0)
    assert info == {"source": "inventory_forecast", "scale": pytest.approx(1.5), "status": "applied"}
    assert out["demand_forecast_30d"].sum() == pytest.approx(60.0)
    assert list(out["demand_forecast_30d"]) == pytest.approx([45.0, 15.0])           # 3:1 stays 3:1


def test_days_of_supply_is_recomputed_from_the_aligned_demand_not_left_on_the_old_one():
    raw = _lines()
    raw["days_of_supply"] = [40 / (30 / 30), 20 / (10 / 30)]                           # what the repository computed on the old demand
    out, _ = sp.align_to_forecast(raw, 60.0)
    assert list(out["days_of_supply"]) == [round(40 / (45 / 30)), round(20 / (15 / 30))]


def test_a_line_with_no_demand_still_reads_999_days_like_everywhere_else():
    raw = _raw([{"vehicle_id": "V1", "current_stock": 5, "demand_forecast_30d": 0},
                {"vehicle_id": "V2", "model": "B", "current_stock": 5, "demand_forecast_30d": 30}])
    out, _ = sp.align_to_forecast(raw, 45.0)
    assert out["days_of_supply"].iloc[0] == 999


@pytest.mark.parametrize("forecast,status", [(None, "no_forecast"), (0, "no_forecast"), (5, "out_of_range"), (500, "out_of_range")])
def test_when_no_forecast_applies_the_demand_is_left_exactly_as_the_data_has_it(forecast, status):
    out, info = sp.align_to_forecast(_lines(), forecast)
    assert info["status"] == status and info["scale"] == 1.0
    assert list(out["demand_forecast_30d"]) == [30, 10]


def test_recent_sales_stand_in_when_the_file_has_no_demand_column_and_are_then_aligned_too():
    raw = _raw([{"vehicle_id": "V1", "current_stock": 40, "demand_forecast_30d": 0, "units_sold_last_30d": 30},
                {"vehicle_id": "V2", "model": "B", "current_stock": 20, "demand_forecast_30d": 0, "units_sold_last_30d": 10}])
    out, info = sp.align_to_forecast(raw, 60.0)
    assert info["source"] == "recent_sales" and out["demand_forecast_30d"].sum() == pytest.approx(60.0)


def test_the_original_snapshot_is_never_modified():
    raw = _lines()
    sp.align_to_forecast(raw, 60.0)
    assert list(raw["demand_forecast_30d"]) == [30, 10]


# ── the stock plan and the page read the same demand ─────────────────────────────────────────────────────────────
def test_the_stock_plan_and_the_aligned_page_use_identical_per_line_demand():
    raw = _lines()
    aligned, _ = sp.align_to_forecast(raw, 60.0)
    plan = sp.build_plan(health.position_frame(raw), forecast_next_month=60.0, rows=1000)
    plan_demand = {o["vehicle"]: o["monthly_demand"] for o in plan["order"]}
    page_demand = {f"Acme {m} LX": round(d, 1) for m, d in zip(aligned["model"], aligned["demand_forecast_30d"])}
    assert plan_demand and all(plan_demand[k] == page_demand[k] for k in plan_demand)


# ── the cards use the account's own assumptions ──────────────────────────────────────────────────────────────────
def test_the_holding_cost_card_uses_the_accounts_floorplan_rate_not_a_fixed_one():
    snap = health.position_frame(_lines())
    base = health.kpis(snap, 90)
    custom = health.kpis(snap, 90, apr=0.10)
    assert base["floorplan_per_month"] == pytest.approx(base["cost_value"] * health.FLOORPLAN_APR / 12)
    assert custom["floorplan_per_month"] == pytest.approx(custom["cost_value"] * 0.10 / 12)


def test_gross_at_risk_uses_the_accounts_gross_margin():
    raw = _raw([{"vehicle_id": "V1", "current_stock": 1, "demand_forecast_30d": 30, "stockout_risk_score": 1.0}])
    a = health.position_frame(raw)["_gp_at_risk"].iloc[0]
    b = health.position_frame(raw, gross_margin=0.16)["_gp_at_risk"].iloc[0]
    assert b == pytest.approx(a * 2) and a == pytest.approx(1.0 * 30 * 30000 * health.NEW_VEHICLE_GROSS_MARGIN)


def test_the_kpis_follow_the_aligned_demand_so_days_of_supply_matches_the_stock_plan():
    raw = _lines()
    before = health.kpis(health.position_frame(raw), 90)["net_days_supply"]
    aligned, _ = sp.align_to_forecast(raw, 60.0)
    after = health.kpis(health.position_frame(aligned), 90)["net_days_supply"]
    assert before == pytest.approx(60 / (40 / 30)) and after == pytest.approx(60 / (60 / 30))     # 45 days then 30 days


# ── the coverage chart reads the forecast months ─────────────────────────────────────────────────────────────────
def test_the_ninety_day_demand_is_the_forecasts_three_month_total():
    aligned, _ = sp.align_to_forecast(_lines(), 1334.5)
    cov = health.coverage(health.position_frame(aligned), months=[1334.5, 1183.2, 1167.4])
    assert [d["days"] for d in cov["demand"]] == [30, 60, 90]
    assert [round(d["units"], 1) for d in cov["demand"]] == [1334.5, 2517.7, 3685.1]


def test_without_forecast_months_the_current_daily_rate_is_extended_as_before():
    cov = health.coverage(health.position_frame(_lines()))
    assert [round(d["units"]) for d in cov["demand"]] == [40, 80, 120]


def test_fewer_than_three_forecast_months_are_padded_with_the_last_one():
    cov = health.coverage(health.position_frame(_lines()), months=[100.0, 50.0])
    assert [d["units"] for d in cov["demand"]] == [100.0, 150.0, 200.0]


def test_coverage_is_none_when_there_is_no_demand_at_all():
    assert health.coverage(health.position_frame(_raw([{"vehicle_id": "V1", "current_stock": 5}])), months=[10, 10, 10]) is None


# ── the Overview's aged-stock play and the Inventory page describe the same cars with the same numbers ─────────────
def test_the_aged_stock_play_and_the_inventory_page_agree_on_capital_and_holding_cost():
    from backend.analytics import decision_engine as engine

    raw = _raw([{"vehicle_id": "V1", "current_stock": 30, "days_in_stock": 111, "demand_forecast_30d": 10, "estimated_holding_cost": 14328.0},
                {"vehicle_id": "V2", "model": "B", "current_stock": 25, "days_in_stock": 94, "demand_forecast_30d": 10, "estimated_holding_cost": 9353.0}])
    raw["inventory_value_amt"] = raw["current_stock"] * raw["price"]
    page = health.kpis(health.position_frame(raw), 90)
    play = engine.aged_by_store(raw).iloc[0]
    assert play["units"] == page["aged_units"] == 55
    assert play["value"] == pytest.approx(page["aged_capital"])                       # invoice cost on both
    assert play["monthly_hold"] == pytest.approx(page["aged_burn_per_month"])
    assert play["daily_hold"] == pytest.approx((14328 + 9353) / 30)                   # about 789 a day, not the 28 of two per-car rates added


def test_per_car_daily_rates_are_never_added_up_as_if_they_were_totals():
    from backend.analytics import decision_engine as engine

    raw = _raw([{"vehicle_id": "V1", "current_stock": 30, "days_in_stock": 120, "estimated_holding_cost": 30 * 16.0 * 30},
                {"vehicle_id": "V2", "model": "B", "current_stock": 25, "days_in_stock": 120, "estimated_holding_cost": 25 * 12.0 * 30}])
    raw["inventory_value_amt"] = raw["current_stock"] * raw["price"]
    assert engine.aged_by_store(raw).iloc[0]["daily_hold"] == pytest.approx(30 * 16 + 25 * 12)      # 780, not 16 + 12
