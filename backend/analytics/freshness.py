"""
How old an account's data is, relative to today. A plan built from data that stopped weeks ago must say so: a forecast
"for Sep-Nov" shown in mid-November is partly history, not a plan.

Pure functions, no data access. `today` is injectable so the rules can be tested.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

STALE_AFTER_DAYS = 35      # a full month plus a few days for the upload to arrive


def data_age(last_date, today: date | None = None, stale_after: int = STALE_AFTER_DAYS) -> dict | None:
    """When the data ends, how many days ago that was, and whether that is too old to call current."""
    if last_date is None or pd.isna(last_date):
        return None
    today = today or date.today()
    last = pd.Timestamp(last_date).date()
    days = max((today - last).days, 0)
    return {"as_of": last.isoformat(), "age_days": days, "stale": days > stale_after}


def months_already_over(month_starts, today: date | None = None) -> list[str]:
    """Which of these months (first-of-month dates) had already finished by `today`."""
    today = today or date.today()
    over = []
    for m in month_starts:
        start = pd.Timestamp(m)
        if (start + pd.offsets.MonthEnd(0)).date() < today:
            over.append(start.strftime("%Y-%m-%d"))
    return over
