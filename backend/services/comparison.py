"""Comparative Analytics: year-over-year tracking and what is driving the movement."""
import pandas as pd

from backend.analytics import yoy_attribution as ya
from backend.db.session import with_session
from backend.repositories import sales as sales_repo
from backend.services import projection
from backend.services.overview import project_series

SPECIFIC_LABEL = ya.SPECIFIC_LABEL
watch_cards = ya.watch_cards
__all__ = ["SPECIFIC_LABEL", "driver_split", "drivers", "project_series", "scope_monthly_trend", "revenue_story", "tracking",
           "watch_cards", "yoy_summary"]

DIMENSIONS = ("store", "brand", "category")


@with_session
def yoy_summary(session, filters: dict, measure: str) -> dict | None:
    return ya.summary(session, filters, measure)


@with_session
def revenue_story(session, filters: dict) -> dict:
    """Why revenue moved against the year before, as plain money-in / money-out parts that add up to the change."""
    return ya.revenue_story_for(session, filters)


@with_session
def driver_split(session, filters: dict, dimension: str, measure: str) -> pd.DataFrame | None:
    return ya.driver_split(session, filters, dimension, measure)


@with_session
def scope_monthly_trend(session, filters: dict) -> pd.DataFrame:
    return sales_repo.get_scope_monthly_trend(session, filters)


def tracking(filters: dict, measure: str) -> dict:
    """
    This calendar year against last on a Jan–Dec axis, with the rest of the current year filled in as a seasonal
    forecast. `measure` is "units" or "revenue".
    """
    summary = yoy_summary(filters, measure)
    if summary is None:
        return {"status": "no_sales"}
    trend = scope_monthly_trend(filters)
    if trend.empty:
        return {"status": "no_history"}

    series = trend.set_index("date")["units" if measure == "units" else "revenue"].astype(float).sort_index()
    # A half-booked trailing month would anchor both the booked line and the forecast too low.
    if len(series) >= 14 and series.iloc[-1] < 0.55 * series.iloc[-13:-1].mean():
        series = series.iloc[:-1]

    year = int(series.index[-1].year)
    last_year = series[series.index.year == year - 1]
    this_year = series[series.index.year == year]
    months_ahead = 12 - len(this_year)
    forecast = (projection.project(series, months_ahead, target="units_sold" if measure == "units" else "total_revenue_incl_tax",
                                   group_scope=projection.is_group_scope(filters))
                if months_ahead > 0 else pd.Series(dtype=float))
    forecast = forecast[forecast.index.year == year]

    def by_month(s: pd.Series) -> dict[int, float]:
        return {int(d.month): float(v) for d, v in s.items()}

    ly, cy, fc = by_month(last_year), by_month(this_year), by_month(forecast)
    booked_months = sorted(cy)
    bridge_at = booked_months[-1] if booked_months else None
    rows = []
    for m in range(1, 13):
        rows.append({
            "month": m,
            "last_year": ly.get(m),
            "booked": cy.get(m),
            # The forecast line starts at the last booked month so the two segments join.
            "forecast": cy[m] if (fc and m == bridge_at) else fc.get(m),
        })

    ly_total = float(last_year.sum())
    projected_total = float(this_year.sum() + forecast.sum())
    return {
        "status": "ok",
        "windows": summary["windows"],
        "comparable": summary["comparable"],
        "year": year,
        "rows": rows,
        "has_forecast": bool(fc),
        "complete_year": len(this_year) >= 12,
        "projected_total": projected_total,
        "last_year_total": ly_total,
        "projected_yoy_pct": (projected_total / ly_total - 1) * 100 if ly_total else None,
    }


BARS_EACH_SIDE = 5


def drivers(filters: dict, dimension: str, measure: str) -> dict:
    """
    What moved the year-over-year change: each entity's move split into the group-wide part and its own part. `rows` are the
    biggest gains and the biggest drops against the group (a few of each side); `watch` are the cards worth acting on.
    """
    split = driver_split(filters, dimension, measure)
    if split is None or split.empty:
        return {"status": "no_prior_year"}
    gains = split[split["specific"] > 0].nlargest(BARS_EACH_SIDE, "specific")
    drops = split[split["specific"] < 0].nsmallest(BARS_EACH_SIDE, "specific")
    shown = pd.concat([drops, gains]).sort_values("specific")
    return {
        "status": "ok",
        "dimension": dimension,
        "specific_label": SPECIFIC_LABEL.get(dimension, "Specific"),
        "n_significant": int(split["significant"].sum()),
        "rows": shown[["name", "total", "structural", "specific", "significant"]],
        "watch": watch_cards(split),
    }
