import json
from datetime import date, timedelta

import numpy as np
import pandas as pd

from backend.analytics import retention as r
from backend.api.serialize import to_jsonable


def _queue():
    return pd.DataFrame([
        {"customer_id": "C1", "reason": "Lease maturing", "when_days": 20.0, "opportunity_amt": 3000.0},
        {"customer_id": "C2", "reason": "Lease maturing", "when_days": 90.0, "opportunity_amt": 2500.0},
        {"customer_id": "C3", "reason": "Overdue for next vehicle", "when_days": np.nan, "opportunity_amt": 4000.0},
        {"customer_id": "C4", "reason": "Churn-risk spike", "when_days": np.nan, "opportunity_amt": 1000.0},
    ])


def test_the_queue_summary_has_one_row_per_reason_most_actionable_first_with_money_and_soonest_date():
    s = r.queue_summary(_queue())
    assert [x["reason"] for x in s] == ["Lease maturing", "Overdue for next vehicle", "Churn-risk spike"]
    lease = s[0]
    assert (lease["customers"], lease["opportunity_amt"], lease["soonest_days"], lease["play"]) == (2, 5500.0, 20, "Lease pull-ahead offer")
    assert s[1]["soonest_days"] is None
    assert r.queue_summary(pd.DataFrame()) == [] and r.queue_summary(None) == []


def test_neighbours_give_the_place_in_the_list_and_both_sides_and_none_when_unlisted():
    q = _queue()
    assert r.neighbours(q, "C2") == {"index": 2, "total": 4, "prev_id": "C1", "next_id": "C3"}
    assert r.neighbours(q, "C1")["prev_id"] is None and r.neighbours(q, "C4")["next_id"] is None
    assert r.neighbours(q, "NOPE") is None and r.neighbours(pd.DataFrame(), "C1") is None


def _row(**extra):
    base = {
        "customer_id": "C9", "name": "Jane Doe", "customer_type": "Private", "city": "Köln", "region": "NRW",
        "customer_segment": "Loyal Repeat", "email_opt_in": True, "preferred_fuel_type": "Hybrid", "preferred_vehicle_category": "SUV",
        "lifetime_revenue": 120000.0, "n_deals": 3, "first_deal": pd.Timestamp("2018-03-01"), "last_deal": pd.Timestamp("2024-05-10"),
        "months_since_last_deal": 20.5, "cadence_months": 31.0, "churn_risk_score": 0.4, "loyalty_score": 71.0,
        "marketing_response_score": np.nan,
        "next_lease_maturity": pd.Timestamp(date.today() + timedelta(days=30)), "lease_vehicle": "Audi A4", "lease_store": "Audi Zentrum Köln",
        # fields the page must never carry
        "age": 52, "gender": "F", "nationality": "DE", "occupation": "Engineer", "annual_income": 98000.0, "credit_score": 780,
        "postal_code": "50667", "years_at_address": 9,
    }
    return pd.Series({**base, **extra})


def _deals():
    return pd.DataFrame([
        {"sale_date": pd.Timestamp("2024-05-10"), "brand": "Audi", "model": "A4", "vehicle_category": "Sedan", "financing_type": "Lease",
         "lease_maturity_date": pd.Timestamp("2027-05-10"), "revenue": 52000.0, "units": 1, "store": "Audi Zentrum Köln", "store_id": "D5"},
        {"sale_date": pd.Timestamp("2018-03-01"), "brand": "VW", "model": "Golf", "vehicle_category": "Compact", "financing_type": "Cash",
         "lease_maturity_date": pd.NaT, "revenue": 30000.0, "units": 1, "store": "VW Zentrum Köln", "store_id": "D6"},
    ])


def _queue_row():
    return pd.Series({"customer_id": "C9", "reason": "Lease maturing", "play": "Lease pull-ahead offer", "when_days": 30.0,
                      "vehicle": "Audi A4", "opportunity_amt": 3200.0, "store": "Audi Zentrum Köln"})


def test_the_profile_never_carries_the_sensitive_personal_fields():
    p = r.profile(_row(), _deals(), _queue_row(), {"Audi Zentrum Köln": "D5"})
    text = json.dumps(to_jsonable(p))
    for key in ("age", "gender", "nationality", "occupation", "annual_income", "credit_score", "postal_code", "years_at_address"):
        assert f'"{key}"' not in text
    for value in ("Engineer", "98000", "780", "50667"):
        assert value not in text
    assert set(p["customer"]) == {"customer_id", "name", "customer_type", "city", "region", "segment", "email_opt_in", "preferred_fuel",
                                  "preferred_category"}
    assert set(p["relationship"]) == {"lifetime_revenue", "deals", "first_deal", "last_deal", "months_since_last_deal", "cadence_months",
                                      "churn_risk", "loyalty", "marketing_response"}


def test_the_profile_reads_the_lease_the_reason_and_the_deals_in_plain_values():
    p = r.profile(_row(), _deals(), _queue_row(), {"Audi Zentrum Köln": "D5"})
    assert p["lease"] == {"maturity_date": (date.today() + timedelta(days=30)).isoformat(), "days": 30, "vehicle": "Audi A4",
                          "store": "Audi Zentrum Köln", "store_id": "D5"}
    assert p["why"]["reason"] == "Lease maturing" and p["why"]["store_id"] == "D5" and p["why"]["opportunity_amt"] == 3200.0
    assert [d["vehicle"] for d in p["deals"]] == ["Audi A4", "VW Golf"] and p["deals"][1]["lease_maturity"] is None
    assert p["relationship"]["marketing_response"] is None and p["relationship"]["deals"] == 3
    json.dumps(to_jsonable(p))                                                   # everything is JSON-safe


def test_a_customer_without_a_lease_or_a_reason_has_none_of_them():
    p = r.profile(_row(next_lease_maturity=pd.NaT), pd.DataFrame(), None, {})
    assert p["lease"] is None and p["why"] is None and p["deals"] == []
