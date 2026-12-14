"""
The Overview, the year-end view and the Monthly Plan must tell the same story: the same months for "this year against last",
and the same forecast numbers. These tests pin that down.
"""
import uuid
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.analytics import yoy_attribution as ya
from backend.core.request_context import tenant_context
from backend.ml import champion as champ
from backend.ml import champion_store as store
from backend.ml import forecast_report as fr
from backend.repositories import sales
from backend.repositories._filters import trailing_year_windows
from backend.services import projection


# ── one definition of "last 12 months against the 12 before" ─────────────────────────────────────────────────────
def test_the_trailing_year_windows_are_the_last_twelve_whole_months_and_the_twelve_before():
    w = trailing_year_windows(date(2026, 8, 31))
    assert w["cur"] == (date(2025, 9, 1), date(2026, 8, 31))
    assert w["prior"] == (date(2024, 9, 1), date(2025, 8, 31))
    assert w["cur_label"] == "Aug 2026"


def test_a_month_the_data_only_partly_covers_is_left_out_rather_than_counted_as_missing_selling_days():
    w = trailing_year_windows(date(2026, 12, 14))
    assert w["cur"] == (date(2025, 12, 1), date(2026, 11, 30))
    assert w["prior"] == (date(2024, 12, 1), date(2025, 11, 30))
    assert w["cur_label"] == "Nov 2026"
    assert w["through"] == date(2026, 12, 14)
    assert trailing_year_windows(date(2026, 12, 31))["cur"] == (date(2026, 1, 1), date(2026, 12, 31))


def test_the_revenue_story_and_the_overview_cards_use_the_very_same_windows():
    end = date(2026, 8, 31)
    assert ya.resolve_windows(end) == trailing_year_windows(end)
    kpi = sales.kpi_windows({"start_date": date(2019, 1, 1), "end_date": end})
    assert kpi["cur"] == ya.resolve_windows(end)["cur"] and kpi["prior"] == ya.resolve_windows(end)["prior"]


# ── the Overview's "vs last year" compares like with like ────────────────────────────────────────────────────────
def test_a_multi_year_window_is_compared_on_its_last_twelve_months_not_against_an_overlapping_copy_of_itself():
    k = sales.kpi_windows({"start_date": date(2019, 1, 1), "end_date": date(2026, 8, 31)})
    assert k["basis"] == "last_12_months"
    assert k["cur"] == (date(2025, 9, 1), date(2026, 8, 31)) and k["prior"] == (date(2024, 9, 1), date(2025, 8, 31))


def test_a_window_of_a_year_or_less_is_compared_with_the_same_dates_a_year_earlier():
    k = sales.kpi_windows({"start_date": date(2025, 1, 1), "end_date": date(2025, 12, 31)})
    assert k["basis"] == "selected_period"
    assert k["cur"] == (date(2025, 1, 1), date(2025, 12, 31)) and k["prior"] == (date(2024, 1, 1), date(2024, 12, 31))


def test_the_boundary_is_a_year_and_a_day():
    one_year = sales.kpi_windows({"start_date": date(2025, 1, 1), "end_date": date(2026, 1, 1)})     # 365 days
    two_years = sales.kpi_windows({"start_date": date(2024, 1, 1), "end_date": date(2026, 1, 3)})    # 733 days
    assert one_year["basis"] == "selected_period" and two_years["basis"] == "last_12_months"


def test_no_dates_means_no_comparison_is_invented():
    assert sales.kpi_windows({}) == {"basis": "selected_period", "cur": None, "prior": None}
    assert sales.kpi_windows(None)["prior"] is None


# ── one projection ───────────────────────────────────────────────────────────────────────────────────────────────
def _monthly(years=5, seed=0, last="2026-08-01"):
    base = np.array([80, 85, 110, 100, 105, 108, 95, 90, 102, 99, 88, 130], dtype=float)
    v = np.tile(base, years) * (1 + np.random.default_rng(seed).normal(0, 0.04, 12 * years))
    return pd.Series(v, index=pd.date_range(end=last, periods=len(v), freq="MS"))


@pytest.fixture(autouse=True)
def _fresh_cache():
    projection.clear_cache()
    yield
    projection.clear_cache()


def _stored(monthly):
    result = champ.select_champion(monthly, models=champ.FAST_CANDIDATES)
    return store.Stored(fingerprint=store.fingerprint(monthly), result=result, forecast=champ.predict(monthly, result, horizon=12))


def test_the_overview_projection_is_the_same_set_of_numbers_the_monthly_plan_shows(monkeypatch):
    s = _monthly()
    stored = _stored(s)
    monkeypatch.setattr(store, "lookup", lambda tenant, target, monthly: stored)
    with tenant_context(uuid.uuid4()):
        overview = projection.project(s, 3, target="units_sold", group_scope=True)
    plan = fr.champion_block(s, 3, 0.0, s.index[-1] + pd.offsets.MonthBegin(1), stored=stored)["forecast"]
    assert [round(float(v), 6) for v in overview] == [round(p["expected"], 6) for p in plan]


def test_a_narrowed_view_never_borrows_the_whole_group_forecast(monkeypatch):
    monkeypatch.setattr(store, "lookup", lambda *a: (_ for _ in ()).throw(AssertionError("must not use the group forecast")))
    with tenant_context(uuid.uuid4()):
        out = projection.project(_monthly(), 3, target="units_sold", group_scope=False)
    assert len(out) == 3 and not out.isna().any()


def test_a_horizon_beyond_the_stored_twelve_months_falls_back_to_the_same_method_run_directly(monkeypatch):
    monkeypatch.setattr(store, "lookup", lambda *a: (_ for _ in ()).throw(AssertionError("stored holds only 12 months")))
    with tenant_context(uuid.uuid4()):
        out = projection.project(_monthly(), 18, target="units_sold", group_scope=True)
    assert len(out) == 18


def test_short_histories_still_get_the_old_run_rate_line_rather_than_nothing(monkeypatch):
    sentinel = pd.Series([1.0, 2.0, 3.0], index=pd.date_range("2026-09-01", periods=3, freq="MS"))
    monkeypatch.setattr(projection.engine, "project_series", lambda s, n: sentinel)
    short = _monthly(years=1)                                       # 12 months: under the two years the forecast needs
    assert projection.project(short, 3).equals(sentinel)


def test_a_half_booked_last_month_is_dropped_so_it_cannot_read_as_a_collapse():
    s = _monthly()
    s.iloc[-1] = s.iloc[-1] * 0.1
    out = projection.project(s, 3)
    assert out.index[0] == s.index[-1]                              # starts at the month that was only partly booked


def test_the_result_is_cached_per_series_so_one_page_asking_four_times_computes_once(monkeypatch):
    calls = []
    real = champ.select_champion
    monkeypatch.setattr(champ, "select_champion", lambda *a, **k: calls.append(1) or real(*a, **k))
    s = _monthly()
    with tenant_context(uuid.uuid4()):
        first = projection.project(s, 3)
        second = projection.project(s, 3)
    assert len(calls) == 1 and first.equals(second)


def test_a_different_series_is_not_served_from_the_cache():
    a, b = _monthly(seed=1), _monthly(seed=2)
    with tenant_context(uuid.uuid4()):
        assert not projection.project(a, 3).equals(projection.project(b, 3))


def test_group_scope_is_only_the_unnarrowed_group():
    assert projection.is_group_scope({"start_date": date(2025, 1, 1)}) is True
    for key in ("region", "city", "brand", "vehicle_category", "fuel_type"):
        assert projection.is_group_scope({key: "X"}) is False


def test_stored_forecasts_match_the_data_to_within_rounding_noise_not_to_the_last_cent():
    a = (60, "2026-08", 4_440_000_123.45)
    assert store.same_data(a, (60, "2026-08", 4_440_000_123.45 + 1e-4))
    assert not store.same_data(a, (60, "2026-08", 4_440_000_123.45 + 50.0))
    assert not store.same_data(a, (61, "2026-08", a[2])) and not store.same_data(a, (60, "2026-07", a[2]))
