from datetime import date

import pandas as pd

from backend.analytics import freshness as fr

TODAY = date(2026, 11, 15)


def test_data_that_ended_months_ago_is_stale_and_says_how_old():
    a = fr.data_age("2026-08-31", today=TODAY)
    assert a == {"as_of": "2026-08-31", "age_days": 76, "stale": True}


def test_data_through_last_month_end_is_current():
    a = fr.data_age(pd.Timestamp("2026-10-31"), today=TODAY)
    assert a["age_days"] == 15 and a["stale"] is False


def test_the_stale_line_is_just_over_a_month_and_a_few_days():
    assert fr.data_age("2026-10-11", today=TODAY)["stale"] is False        # 35 days
    assert fr.data_age("2026-10-10", today=TODAY)["stale"] is True         # 36 days


def test_future_dated_or_missing_data_never_reports_negative_age():
    assert fr.data_age("2026-12-31", today=TODAY)["age_days"] == 0
    assert fr.data_age(None, today=TODAY) is None
    assert fr.data_age(pd.NaT, today=TODAY) is None


def test_months_that_have_already_finished_are_flagged_so_a_plan_does_not_pass_them_off_as_future():
    over = fr.months_already_over(["2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01"], today=TODAY)
    assert over == ["2026-09-01", "2026-10-01"]            # November is still running, December has not started


def test_the_last_day_of_a_month_counts_that_month_as_not_yet_over():
    assert fr.months_already_over(["2026-11-01"], today=date(2026, 11, 30)) == []
    assert fr.months_already_over(["2026-11-01"], today=date(2026, 12, 1)) == ["2026-11-01"]
