"""Store Performance: how each rooftop is tracking."""
import pandas as pd

from backend.analytics.benchmarks import gross_series
from backend.db.session import with_session
from backend.repositories import dealers as dealers_repo

# Trailing-12-month units below this share of a store's own annual target is "behind plan".
BEHIND_PLAN_PCT = 90


@with_session
def dealer_leaderboard(session, filters: dict) -> pd.DataFrame:
    return dealers_repo.get_dealer_performance_leaderboard(session, filters)


def estimated_gross(brands: pd.Series) -> pd.Series:
    """Benchmark gross per unit for each brand (a share of the tenant's own average price for it)."""
    return gross_series(brands)


def scorecard(filters: dict) -> dict:
    """Every rooftop's units, revenue, pace against its own target, growth and showroom conversion."""
    df = dealer_leaderboard({**filters, "store": None})          # the scorecard is always the whole scope, never one store
    if df.empty:
        return {"rows": [], "behind_plan_pct": BEHIND_PLAN_PCT}
    df = df.copy()
    df["units_sold"] = df["units_sold"].fillna(0).astype(int)
    df["revenue"] = df["revenue"].fillna(0)
    # An estimate scaled by each store's own volume and brand mix, not booked gross (sales carry no cost basis).
    df["est_gross"] = df["units_sold"] * estimated_gross(df["brand"])
    return {"rows": df, "behind_plan_pct": BEHIND_PLAN_PCT}


def _rank(series: pd.Series, mask: pd.Series) -> int | None:
    """1-based rank (highest first) of the masked row among those with a value; None when it has no value."""
    if not bool(series[mask].notna().any()):
        return None
    return int(series.rank(ascending=False, method="min")[mask].iloc[0])


def store_detail(filters: dict, dealer_id: str) -> dict:
    """
    One rooftop's standing within the group: its scorecard row, its rank on volume, pace against target and growth, and the
    group's own figures to read it against. Ranks are among the stores in the current scope (the store filter itself is ignored).
    """
    df = dealer_leaderboard({**filters, "store": None})
    if df.empty or not bool((df["dealer_id"] == dealer_id).any()):
        return {"status": "not_found"}
    df = df.copy()
    df["units_sold"] = df["units_sold"].fillna(0).astype(int)
    df["revenue"] = df["revenue"].fillna(0)
    df["est_gross"] = df["units_sold"] * estimated_gross(df["brand"])
    ids = df["dealer_id"]
    row = df[ids == dealer_id].iloc[0]
    prior = float(df["prior_ttm_units"].sum())
    attainment = df["attainment_pct"].dropna()
    return {
        "status": "ok",
        "store": row.to_dict(),
        "n_stores": int(len(df)),
        "rank": {
            "units": _rank(df["units_sold"].astype(float), ids == dealer_id),
            "pace": _rank(df["attainment_pct"], ids == dealer_id),
            "growth": _rank(df["yoy_units_pct"], ids == dealer_id),
            "n_pace": int(attainment.size),
            "n_growth": int(df["yoy_units_pct"].notna().sum()),
        },
        "group": {
            "yoy_units_pct": (float(df["ttm_units"].sum()) / prior - 1) * 100 if prior > 0 else None,
            "median_attainment_pct": float(attainment.median()) if attainment.size else None,
            "close_rate": float(df["close_rate"].mean()) if df["close_rate"].notna().any() else None,
            "avg_days_to_close": float(df["avg_days_to_close"].mean()) if df["avg_days_to_close"].notna().any() else None,
        },
        "behind_plan_pct": BEHIND_PLAN_PCT,
    }
