import pandas as pd
import pytest

from backend.analytics import inventory_health as health
from backend.analytics import stock_plan as sp


def _snap(rows):
    base = {"dealer_id": "D1", "dealer_name": "Store 1", "brand": "Acme", "model": "Roadster", "variant": "LX", "region": "R",
            "current_stock": 0, "transit_stock": 0, "units_ordered": 0, "demand_forecast_30d": 0, "reorder_point": 0,
            "price": 30000.0, "supplier_lead_time_days": 30, "stockout_risk_score": 0.0, "days_in_stock": 10}
    return health.position_frame(pd.DataFrame([{**base, **r} for r in rows]))


def _line(plan, key="order"):
    return plan[key][0]


def test_short_line_is_ordered_up_to_lead_time_plus_target_days():
    # 30 units/month = 1/day, lead 30 days, 10 on hand: runs out before an order lands
    plan = sp.build_plan(_snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}]))
    o = _line(plan)
    assert o["action"] == "order"
    assert o["qty"] == 80                                   # 1/day * (30 lead + 60 target) - 10 net
    assert o["gross_at_risk"] == pytest.approx(20 * 30000 * 0.08)   # 20 units short over the 30-day lead time
    assert o["capital_needed"] == pytest.approx(80 * 30000 * 0.93)
    assert o["stockout_before_arrival"] is True


def test_inbound_stock_counts_toward_the_position():
    plan = sp.build_plan(_snap([{"vehicle_id": "V1", "current_stock": 10, "transit_stock": 30, "units_ordered": 40, "demand_forecast_30d": 30}]))
    assert plan["order"] == [] and plan["hold_count"] == 1       # net 80 vs 1/day * (30 lead + 14 safety): covered


def test_overstocked_line_is_reduced_with_carry_cost():
    # 1/day, 150 on hand: 150 days of supply vs a 75-day ceiling
    plan = sp.build_plan(_snap([{"vehicle_id": "V1", "current_stock": 150, "demand_forecast_30d": 30}]))
    r = _line(plan, "reduce")
    assert r["action"] == "reduce" and r["qty"] == 150 - 75
    assert r["capital_tied"] == pytest.approx(75 * 30000 * 0.93)
    assert r["carry_per_month"] == pytest.approx(r["capital_tied"] * 0.075 / 12)


def test_a_line_that_does_not_sell_is_cleared_not_reordered():
    rows = [{"vehicle_id": "V1", "current_stock": 6, "demand_forecast_30d": 0},
            {"vehicle_id": "V2", "model": "Seller", "current_stock": 60, "demand_forecast_30d": 30}]   # the group does sell
    plan = sp.build_plan(_snap(rows))
    r = _line(plan, "reduce")
    assert r["qty"] == 6 and r["not_selling"] is True and plan["order"] == []


def test_a_line_with_no_stock_and_no_demand_is_ignored():
    rows = [{"vehicle_id": "V1", "current_stock": 0, "demand_forecast_30d": 0},
            {"vehicle_id": "V2", "model": "Seller", "current_stock": 60, "demand_forecast_30d": 30}]
    plan = sp.build_plan(_snap(rows))
    assert plan["order"] == [] and plan["reduce"] == [] and plan["hold_count"] == 2


def test_healthy_line_is_held():
    plan = sp.build_plan(_snap([{"vehicle_id": "V1", "current_stock": 60, "demand_forecast_30d": 30}]))
    assert plan["order"] == [] and plan["reduce"] == [] and plan["hold_count"] == 1


def test_the_order_trigger_is_lead_time_plus_safety_days():
    def ordered(stock):   # 1/day, 30-day lead: trigger at 44 units of net position
        return bool(sp.build_plan(_snap([{"vehicle_id": "V1", "current_stock": stock, "demand_forecast_30d": 30}]))["order"])

    assert ordered(43) is True and ordered(44) is False


def test_stores_are_summed_per_vehicle():
    rows = [{"vehicle_id": "V1", "dealer_id": "D1", "current_stock": 5, "demand_forecast_30d": 15},
            {"vehicle_id": "V1", "dealer_id": "D2", "dealer_name": "Store 2", "current_stock": 5, "demand_forecast_30d": 15}]
    plan = sp.build_plan(_snap(rows))
    o = _line(plan)
    assert o["stores"] == 2 and o["on_hand"] == 10 and o["monthly_demand"] == 30


def test_orders_rank_by_gross_at_risk_and_money_totals_are_not_mixed():
    rows = [{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30, "price": 20000.0},
            {"vehicle_id": "V2", "model": "Big", "current_stock": 10, "demand_forecast_30d": 30, "price": 60000.0},
            {"vehicle_id": "V3", "model": "Old", "current_stock": 200, "demand_forecast_30d": 30}]
    plan = sp.build_plan(_snap(rows))
    assert [o["vehicle"].split()[1] for o in plan["order"]] == ["Big", "Roadster"]
    s = plan["summary"]
    assert s["order_lines"] == 2 and s["reduce_lines"] == 1
    assert s["gross_at_risk"] == pytest.approx(sum(o["gross_at_risk"] for o in plan["order"]))
    assert "total_money" not in s                          # one-off gross at risk and monthly carry are never added


def test_forecast_sets_the_level_and_the_inventory_data_sets_the_mix():
    snap = _snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30},
                  {"vehicle_id": "V2", "model": "B", "current_stock": 10, "demand_forecast_30d": 10}])
    plain = sp.build_plan(snap)
    scaled = sp.build_plan(snap, forecast_next_month=60)       # data says 40/month in total; the forecast says 60
    assert scaled["demand_scale"] == pytest.approx(1.5) and scaled["demand_scale_status"] == "applied"
    by = {o["vehicle"].split()[1]: o for o in scaled["order"]}
    assert by["Roadster"]["monthly_demand"] == pytest.approx(45.0) and by["B"]["monthly_demand"] == pytest.approx(15.0)
    assert plain["demand_scale"] == 1.0 and plain["demand_scale_status"] == "no_forecast"


@pytest.mark.parametrize("forecast,status", [(5, "out_of_range"), (500, "out_of_range"), (0, "no_forecast"), (None, "no_forecast")])
def test_a_forecast_that_disagrees_wildly_with_the_data_is_not_blended_silently(forecast, status):
    snap = _snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}])
    plan = sp.build_plan(snap, forecast_next_month=forecast)
    assert plan["demand_scale"] == 1.0 and plan["demand_scale_status"] == status


def test_dealer_assumptions_replace_the_defaults_and_are_reported():
    snap = _snap([{"vehicle_id": "V1", "current_stock": 150, "demand_forecast_30d": 30}])
    plan = sp.build_plan(snap, assumptions={"floorplan_apr_pct": 10.0, "target_days_supply": 45})
    assert plan["assumptions"]["supplied"] == ["floorplan_apr_pct", "target_days_supply"]
    r = _line(plan, "reduce")
    assert r["carry_per_month"] == pytest.approx(r["capital_tied"] * 0.10 / 12)
    assert sp.build_plan(snap)["assumptions"]["supplied"] == []


def test_a_bigger_target_cover_orders_more():
    snap = _snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}])
    assert sp.build_plan(snap, assumptions={"target_days_supply": 90})["order"][0]["qty"] == 110


def test_empty_snapshot_gives_an_empty_plan():
    snap = _snap([{"vehicle_id": "V1", "current_stock": 0, "demand_forecast_30d": 0}]).iloc[0:0]
    plan = sp.build_plan(snap)
    assert plan["order"] == [] and plan["reduce"] == [] and plan["lines"] == 0


@pytest.mark.parametrize("bad", [{"floorplan_apr_pct": 99}, {"floorplan_apr_pct": "abc"}, {"target_days_supply": 3},
                                 {"gross_margin_pct": -5}, {"floorplan_apr_pct": None}, {"unknown_key": 5}])
def test_out_of_range_or_garbage_assumptions_are_ignored_not_used(bad):
    a = sp.resolve_assumptions(bad)
    assert a["supplied"] == [] and {k: a[k] for k in sp.DEFAULTS} == sp.DEFAULTS


def test_the_save_time_and_use_time_limits_are_the_same_object():
    from backend.tenancy import settings

    assert settings._RANGES is sp.RANGES


def test_missing_demand_data_never_tells_a_dealer_to_reduce_everything():
    # a real file with no demand column loads as zeros: every line has stock, none has "demand"
    snap = _snap([{"vehicle_id": f"V{i}", "model": f"M{i}", "current_stock": 20, "demand_forecast_30d": 0} for i in range(5)])
    plan = sp.build_plan(snap)
    assert plan["status"] == "no_demand_data" and plan["demand_source"] == "none"
    assert plan["order"] == [] and plan["reduce"] == [] and plan["summary"]["reduce_units"] == 0


def test_recent_sales_stand_in_when_the_data_has_no_demand_forecast():
    rows = [{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 0, "units_sold_last_30d": 30}]
    plan = sp.build_plan(_snap(rows))
    assert plan["demand_source"] == "recent_sales" and plan.get("status") is None
    o = _line(plan)
    assert o["monthly_demand"] == 30 and o["qty"] == 80          # same as a 30/month forecast would give


def test_the_inventory_forecast_is_used_when_it_exists_even_if_recent_sales_differ():
    rows = [{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30, "units_sold_last_30d": 5}]
    plan = sp.build_plan(_snap(rows))
    assert plan["demand_source"] == "inventory_forecast" and _line(plan)["monthly_demand"] == 30


def test_lines_low_on_the_lot_but_covered_by_inbound_are_counted_not_ordered():
    # 1/day, 30-day lead: trigger 44. On hand 10 (low) + 40 inbound = 50 (covered)
    rows = [{"vehicle_id": "V1", "current_stock": 10, "transit_stock": 20, "units_ordered": 20, "demand_forecast_30d": 30}]
    plan = sp.build_plan(_snap(rows))
    assert plan["order"] == [] and plan["pipeline_covered"] == {"lines": 1, "inbound_units": 40}


def test_a_line_with_nothing_inbound_is_not_counted_as_covered():
    plan = sp.build_plan(_snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}]))
    assert plan["pipeline_covered"] == {"lines": 0, "inbound_units": 0} and len(plan["order"]) == 1


# ── the Order list split by store (the "Reorder priorities" table) ───────────────────────────────────────────────
def _three_stores(stocks=(2, 10, 40)):
    rows = [{"vehicle_id": "V1", "dealer_id": f"D{i}", "dealer_name": f"Store {i}", "current_stock": s, "demand_forecast_30d": 30}
            for i, s in enumerate(stocks, start=1)]
    return _snap(rows)


def test_each_vehicles_store_quantities_add_up_to_its_order():
    plan = sp.build_plan(_three_stores())
    order = plan["order"][0]
    stores = [b for b in plan["by_store"] if b["vehicle_id"] == "V1"]
    assert order["qty"] == 218                                         # 3/day x (30 lead + 60 target) - 52 on hand
    assert [b["qty"] for b in stores] == [88, 80, 50] and sum(b["qty"] for b in stores) == order["qty"]
    assert [b["dealer"] for b in stores] == ["Store 1", "Store 2", "Store 3"]


def test_capital_and_gross_at_risk_also_tie_to_the_order_list():
    plan = sp.build_plan(_three_stores())
    order = plan["order"][0]
    stores = plan["by_store"]
    assert sum(b["capital_needed"] for b in stores) == pytest.approx(order["capital_needed"], abs=0.05)
    assert sum(b["gross_at_risk"] for b in stores) == pytest.approx(order["gross_at_risk"], abs=0.05)
    assert plan["summary"]["order_units"] == sum(b["qty"] for b in stores) and plan["summary"]["order_stores"] == 3


def test_a_store_that_is_long_gets_nothing_even_though_the_group_is_short():
    # group: 112 on hand against a 132 trigger, so it orders 158; Store 3 alone holds 100 and needs none of it
    plan = sp.build_plan(_three_stores(stocks=(2, 10, 100)))
    stores = {b["dealer"]: b["qty"] for b in plan["by_store"]}
    assert plan["order"][0]["qty"] == 158 and "Store 3" not in stores
    assert stores == {"Store 1": 83, "Store 2": 75} and sum(stores.values()) == 158      # shares of 88 and 80, whole units


def test_every_vehicle_in_the_order_list_appears_in_the_store_split_and_nothing_else_does():
    rows = [{"vehicle_id": f"V{i}", "model": f"M{i}", "current_stock": 1, "demand_forecast_30d": 30} for i in range(5)]
    rows.append({"vehicle_id": "OK", "model": "Fine", "current_stock": 100, "demand_forecast_30d": 30})
    plan = sp.build_plan(_snap(rows))
    assert {o["vehicle_id"] for o in plan["order"]} == {b["vehicle_id"] for b in plan["by_store"]} == {f"V{i}" for i in range(5)}


def test_whole_units_are_rounded_with_the_largest_remainder_so_nothing_is_lost():
    stores = pd.DataFrame({"dealer_name": list("ABC"), "current_stock": [0, 0, 0], "_inbound": [0, 0, 0], "_daily": [1 / 3] * 3,
                           "_lead": [30.0] * 3})
    out = sp.split_by_store(stores, {"qty": 10, "vehicle": "X", "vehicle_id": "X", "gross_at_risk": 0.0}, 60, 1000.0, 0.93)
    assert sorted(b["qty"] for b in out) == [3, 3, 4] and sum(b["qty"] for b in out) == 10


def test_when_no_store_is_short_by_its_own_rule_the_order_still_adds_up_following_demand():
    stores = pd.DataFrame({"dealer_name": ["A", "B"], "current_stock": [500, 500], "_inbound": [0, 0], "_daily": [1.0, 3.0],
                           "_lead": [30.0, 30.0]})
    out = sp.split_by_store(stores, {"qty": 4, "vehicle": "X", "vehicle_id": "X", "gross_at_risk": 0.0}, 60, 1000.0, 0.93)
    assert {b["dealer"]: b["qty"] for b in out} == {"A": 1, "B": 3}


def test_the_order_list_is_no_longer_cut_at_25_vehicles():
    rows = [{"vehicle_id": f"V{i}", "model": f"M{i:02d}", "current_stock": 1, "demand_forecast_30d": 30} for i in range(30)]
    plan = sp.build_plan(_snap(rows))
    assert len(plan["order"]) == plan["summary"]["order_lines"] == 30 and len({b["vehicle_id"] for b in plan["by_store"]}) == 30


def test_no_demand_data_gives_an_empty_store_split():
    snap = _snap([{"vehicle_id": f"V{i}", "model": f"M{i}", "current_stock": 20, "demand_forecast_30d": 0} for i in range(3)])
    plan = sp.build_plan(snap)
    assert plan["by_store"] == [] and plan["by_store_total"] == 0 and plan["summary"]["order_stores"] == 0


# ── the action queue: orders, moves between stores, deferring inbound, clearing surplus ──────────────────────────
def _two_stores(short_stock=2, long_stock=100, long_demand=30, short_demand=60):
    return _snap([
        {"vehicle_id": "V1", "dealer_id": "D1", "dealer_name": "Store 1", "current_stock": short_stock, "demand_forecast_30d": short_demand},
        {"vehicle_id": "V1", "dealer_id": "D2", "dealer_name": "Store 2", "current_stock": long_stock, "demand_forecast_30d": long_demand},
    ])


def test_a_store_about_to_run_dry_is_topped_up_from_a_store_that_holds_too_much():
    plan = sp.build_plan(_two_stores())
    (move,) = [a for a in plan["actions"] if a["kind"] == "transfer"]
    assert (move["from_dealer"], move["to_dealer"], move["qty"]) == ("Store 2", "Store 1", 25)      # Store 2 keeps 75 days of its 1/day
    assert move["to_days_supply"] == 1 and move["from_days_supply"] == 100
    assert move["gross_protected"] == pytest.approx(25 * 30000 * 0.08)


def test_no_move_is_suggested_when_no_store_has_spare_stock():
    plan = sp.build_plan(_two_stores(short_stock=2, long_stock=10))
    assert not [a for a in plan["actions"] if a["kind"] == "transfer"] and plan["actions_summary"]["transfer"] == 0


def test_a_move_never_takes_more_than_the_sender_can_spare_or_the_receiver_needs():
    plan = sp.build_plan(_two_stores(short_stock=10, long_stock=200, short_demand=30, long_demand=30))
    (move,) = [a for a in plan["actions"] if a["kind"] == "transfer"]
    assert move["qty"] == 20                                                                          # 30 days of cover needs 30 - 10; the sender could spare 125
    assert sp.plan_transfers(pd.DataFrame(), {}, 0.08, 75) == []


def test_actions_are_ranked_orders_then_moves_then_deferrals_then_clearing_and_ids_are_unique():
    rows = [
        {"vehicle_id": "A", "model": "Short", "current_stock": 1, "demand_forecast_30d": 30},
        {"vehicle_id": "B", "model": "Long", "current_stock": 200, "transit_stock": 10, "demand_forecast_30d": 30},
        {"vehicle_id": "C", "dealer_id": "D1", "dealer_name": "Store 1", "model": "Split", "current_stock": 2, "demand_forecast_30d": 60},
        {"vehicle_id": "C", "dealer_id": "D2", "dealer_name": "Store 2", "model": "Split", "current_stock": 100, "demand_forecast_30d": 30},
    ]
    plan = sp.build_plan(_snap(rows))
    kinds = [a["kind"] for a in plan["actions"]]
    assert kinds == sorted(kinds, key=["order", "transfer", "defer", "clear"].index)
    assert {"order", "transfer", "defer", "clear"} <= set(kinds)
    assert len({a["id"] for a in plan["actions"]}) == len(plan["actions"])
    s = plan["actions_summary"]
    assert s["total"] == len(plan["actions"]) and s["order"] == plan["summary"]["order_lines"] and s["clear"] == plan["summary"]["reduce_lines"]


def test_clearing_and_deferring_carry_their_own_money_and_the_order_carries_its_stores():
    plan = sp.build_plan(_snap([{"vehicle_id": "B", "current_stock": 200, "transit_stock": 10, "demand_forecast_30d": 30}]))
    clear = next(a for a in plan["actions"] if a["kind"] == "clear")
    defer = next(a for a in plan["actions"] if a["kind"] == "defer")
    assert clear["qty"] == 125 and clear["capital_tied"] == pytest.approx(125 * 30000 * 0.93)       # 200 on hand less 75 days of 1/day
    assert defer["qty"] == 10 and defer["capital_avoided"] == pytest.approx(10 * 30000 * 0.93)
    assert plan["actions_summary"]["capital_free"] == pytest.approx(135 * 30000 * 0.93)
    order = sp.build_plan(_three_stores())["actions"][0]
    assert order["kind"] == "order" and sum(s["qty"] for s in order["stores"]) == order["qty"]


def test_the_action_ids_change_when_the_recommendation_does():
    a = sp.build_plan(_three_stores(stocks=(2, 10, 40)))["actions"][0]["id"]
    b = sp.build_plan(_three_stores(stocks=(2, 10, 30)))["actions"][0]["id"]
    assert a != b


# ── approved actions change the plan: it is shown as if they were carried out ────────────────────────────────────
def test_an_approved_order_counts_as_inbound_so_the_vehicle_leaves_the_order_list():
    positions = _snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}])
    ids = [sp.build_plan(positions)["actions"][0]["id"]]
    after, committed, before = sp.build_plan_with_commitments(positions, ids)
    assert [c["qty"] for c in committed] == [80] and before["summary"]["order_units"] == 80
    assert after["order"] == [] and after["summary"]["order_units"] == 0 and after["summary"]["gross_at_risk"] == 0
    assert after["by_store"] == [] and after["actions"] == []


def test_ids_that_no_longer_match_an_action_are_ignored_and_duplicates_count_once():
    positions = _snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}])
    real = sp.build_plan(positions)["actions"][0]["id"]
    after, committed, before = sp.build_plan_with_commitments(positions, ["order:NOPE:1", "clear:V9:3"])
    assert committed == [] and before is None and after["summary"]["order_units"] == 80
    _, committed, _ = sp.build_plan_with_commitments(positions, [real, real])
    assert len(committed) == 1
    assert sp.build_plan_with_commitments(positions, None)[1:] == ([], None)


def test_an_approved_order_adds_each_stores_share_to_that_stores_inbound():
    positions = _three_stores()
    plan = sp.build_plan(positions)
    order = next(a for a in plan["actions"] if a["kind"] == "order")
    moved = sp.apply_commitments(positions, [order])
    by_store = moved.set_index("dealer_name")["_inbound"].to_dict()
    assert by_store == {s["dealer"]: s["qty"] for s in order["stores"]} and sum(by_store.values()) == order["qty"]


def test_an_approved_move_shifts_units_between_the_two_stores_and_leaves_the_group_total():
    positions = _two_stores()
    move = next(a for a in sp.build_plan(positions)["actions"] if a["kind"] == "transfer")
    moved = sp.apply_commitments(positions, [move]).set_index("dealer_name")["current_stock"].to_dict()
    assert moved == {"Store 1": 27, "Store 2": 75} and sum(moved.values()) == 102
    after, committed, _ = sp.build_plan_with_commitments(positions, [move["id"]])
    assert len(committed) == 1 and not [a for a in after["actions"] if a["kind"] == "transfer"]


def test_approving_a_deferral_and_a_clear_removes_the_surplus_from_the_reduce_list():
    positions = _snap([{"vehicle_id": "B", "current_stock": 200, "transit_stock": 10, "demand_forecast_30d": 30}])
    base = sp.build_plan(positions)
    ids = [a["id"] for a in base["actions"] if a["kind"] in ("defer", "clear")]
    assert len(ids) == 2 and base["summary"]["reduce_units"] == 125
    after, committed, before = sp.build_plan_with_commitments(positions, ids)
    assert len(committed) == 2 and after["reduce"] == [] and after["summary"]["capital_tied"] == 0
    assert before["summary"]["capital_tied"] == pytest.approx(125 * 30000 * 0.93)


def test_the_raw_columns_stay_in_step_so_the_kpis_and_coverage_follow_an_approval():
    positions = _snap([{"vehicle_id": "B", "current_stock": 200, "transit_stock": 6, "units_ordered": 4, "demand_forecast_30d": 30, "estimated_holding_cost": 500.0}])
    plan = sp.build_plan(positions)
    done = sp.resolve_committed(plan, [a["id"] for a in plan["actions"]])
    assert {a["kind"] for a in done} == {"defer", "clear"}
    moved = sp.apply_commitments(positions, done)
    row = moved.iloc[0]
    assert (row["current_stock"], row["units_ordered"] + row["transit_stock"]) == (75, 0) and row["units_ordered"] == 0 and row["transit_stock"] == 0
    again = health.position_frame(moved)                                       # re-deriving from the raw columns agrees
    assert again.iloc[0]["_inbound"] == 0 and again.iloc[0]["current_stock"] == 75
    k_before, k_after = health.kpis(positions, 90), health.kpis(again, 90)
    assert k_after["units"] == 75 and k_after["on_order"] == 0 and k_after["in_transit"] == 0
    assert k_after["cost_value"] < k_before["cost_value"]
    assert health.coverage(again)["with_pipeline"] == 75


def test_an_approved_order_shows_up_in_the_coverage_pipeline():
    positions = _snap([{"vehicle_id": "A", "current_stock": 1, "demand_forecast_30d": 30}])
    order = sp.build_plan(positions)["actions"][0]
    moved = health.position_frame(sp.apply_commitments(positions, [order]))
    assert health.coverage(positions)["with_pipeline"] == 1 and health.coverage(moved)["with_pipeline"] == 1 + order["qty"]


def test_approving_one_action_leaves_the_others_open():
    rows = [{"vehicle_id": "A", "model": "Short", "current_stock": 1, "demand_forecast_30d": 30},
            {"vehicle_id": "B", "model": "Long", "current_stock": 200, "demand_forecast_30d": 30}]
    positions = _snap(rows)
    order = next(a for a in sp.build_plan(positions)["actions"] if a["kind"] == "order")
    after, _, _ = sp.build_plan_with_commitments(positions, [order["id"]])
    assert [a["kind"] for a in after["actions"]] == ["clear"]


def test_an_id_prefix_keeps_a_single_stores_action_ids_apart_and_approvals_still_resolve():
    positions = _snap([{"vehicle_id": "V1", "current_stock": 10, "demand_forecast_30d": 30}])
    group = sp.build_plan(positions)["actions"][0]["id"]
    store = sp.build_plan(positions, id_prefix="D7:")["actions"][0]["id"]
    assert store == f"D7:{group}" and store != group
    after, committed, _ = sp.build_plan_with_commitments(positions, [store], id_prefix="D7:")
    assert len(committed) == 1 and after["order"] == []
    assert sp.build_plan_with_commitments(positions, [group], id_prefix="D7:")[1] == []     # the group's id means nothing here


def test_no_demand_data_gives_no_actions():
    plan = sp.build_plan(_snap([{"vehicle_id": "V", "current_stock": 20, "demand_forecast_30d": 0}]))
    assert plan["actions"] == [] and plan["actions_summary"]["total"] == 0
