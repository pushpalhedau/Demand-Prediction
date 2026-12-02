from datetime import date

import pytest

from backend.analytics import yoy_attribution as ya


def _core(start=1000.0, volume=200.0, price_mix=100.0, selling_days=-20.0, network=20.0, comparable=True):
    # the bridge identity: end = start + selling days + network + comp, and comp = volume + price & mix
    end = start + selling_days + network + volume + price_mix
    return {"revenue": {"start": start, "end": end, "volume": volume, "price_mix": price_mix, "selling_days": selling_days,
                        "network": network},
            "comparable": comparable, "windows": {"cur": (date(2025, 9, 1), date(2026, 8, 31))},
            "opened": ["New Store"], "closed": []}


def test_the_parts_add_up_exactly_to_the_change_in_revenue():
    r = ya.revenue_story(_core())
    assert r["status"] == "ok" and r["start"] == 1000.0 and r["end"] == 1300.0 and r["delta"] == 300.0
    assert sum(p["amount"] for p in r["parts"]) == pytest.approx(r["delta"])
    assert r["delta_pct"] == pytest.approx(30.0)


def test_parts_are_listed_biggest_first_with_their_sign():
    r = ya.revenue_story(_core())
    assert [p["key"] for p in r["parts"]] == ["volume", "price_mix", "selling_days", "network"]
    assert [p["amount"] for p in r["parts"]] == [200.0, 100.0, -20.0, 20.0]    # fewer selling days took money out


def test_a_part_too_small_to_matter_is_folded_into_other_and_the_total_still_adds_up():
    r = ya.revenue_story(_core(selling_days=-1.0, network=0.5))     # both are far under 0.25% of 1,000
    keys = [p["key"] for p in r["parts"]]
    assert keys == ["volume", "price_mix", "other"]
    assert r["parts"][-1]["amount"] == pytest.approx(-0.5)
    assert sum(p["amount"] for p in r["parts"]) == pytest.approx(r["delta"])


def test_a_falling_year_reports_negative_parts_and_a_negative_change():
    r = ya.revenue_story(_core(volume=-150.0, price_mix=-50.0, selling_days=0.0, network=0.0))
    assert r["delta"] == -200.0 and r["delta_pct"] == pytest.approx(-20.0)
    assert all(p["amount"] < 0 for p in r["parts"]) and [p["key"] for p in r["parts"]] == ["volume", "price_mix"]


def test_no_prior_year_or_an_unfair_comparison_says_so_instead_of_inventing_a_story():
    assert ya.revenue_story(None) == {"status": "no_prior_year"}
    assert ya.revenue_story(_core(start=0.0))["status"] == "no_prior_year"
    assert ya.revenue_story(_core(comparable=False))["status"] == "not_comparable"


def test_the_window_end_and_opened_closed_stores_travel_with_the_story():
    r = ya.revenue_story(_core())
    assert r["window_end"] == "2026-08-31" and r["opened"] == ["New Store"] and r["closed"] == []
