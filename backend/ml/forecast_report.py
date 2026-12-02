"""
The Demand Forecast tab as data: a baseline model turned into a whole-calendar-month forecast window with its
confidence range, seasonality, and the effect of any what-if market conditions.

The window starts at the first month that is not yet fully booked (if today is 21 Aug it opens on 1 Aug, and that
month's total is what is booked so far plus the projection for the rest of it). That keeps the chart, the headline
number and the "next N months" wording in agreement.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from backend.analytics import freshness
from backend.analytics.what_if import LOAN_MONTHS, net_response_pct
from backend.core.config import get_settings
from backend.core.request_context import require_tenant_id
from backend.ml import champion as champ
from backend.ml import champion_store
from backend.ml.demand_forecast import get_external_factor_stats, train_prophet_model

CONFIDENCE_LEVEL = 0.80
# Summing a model's daily bounds over a month assumes every day's error moves the same way. They partly cancel, so the
# monthly total is far less uncertain than that sum implies: shrink the half-width toward the sqrt-of-N scaling.
_BAND_SHRINK = 0.55

# The levers a dealer GM can reason about; each maps to a real column of the tenant's external factors.
LEVERS = {
    "crude_oil_price_usd": {"unit": "usd_per_barrel", "step": 1.0},
    "petrol_price_per_litre": {"unit": "per_litre", "step": None},
    "diesel_price_per_litre": {"unit": "per_litre", "step": None},
    "auto_loan_apr_pct": {"unit": "percent", "step": 0.10},
}


def lever_ranges(region: str | None) -> list[dict]:
    """Each available lever with its current value and a sensible slider range."""
    stats = get_external_factor_stats(region=region)
    out = []
    for key, cfg in LEVERS.items():
        if key not in stats:
            continue
        s = stats[key]
        lo = round(max(0.0, s["min"] - (s["max"] - s["min"]) * 0.2), 2)
        hi = round(s["max"] + (s["max"] - s["min"]) * 0.2, 2)
        if hi <= lo:
            hi = lo + max((cfg["step"] or 0.05) * 5, 1.0)
        out.append({"key": key, "unit": cfg["unit"], "current": float(s["last"]), "min": lo, "max": hi,
                    "step": float(cfg["step"] or max(round(s["last"] * 0.02, 2), 0.01))})
    return out


def _window(hist: pd.DataFrame, horizon_months: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    data_end = hist["ds"].max()
    month_end = (data_end + pd.offsets.MonthEnd(0)).normalize()
    start = (data_end + pd.Timedelta(days=1)).normalize() if data_end >= month_end else data_end.normalize().replace(day=1)
    return start, start + pd.DateOffset(months=horizon_months) - pd.Timedelta(days=1)


# Request-time champion uses only the fast baselines: a Prophet backtest means dozens of model fits per request.
# Prophet challengers belong in a background job (see ENHANCEMENTS.md), not here.
_REQUEST_MODELS = champ.FAST_CANDIDATES


def champion_block(monthly: pd.Series, horizon_months: int, current_expected: float, current_window_start: pd.Timestamp,
                   stored: champion_store.Stored | None = None) -> dict:
    """
    The measured-accuracy forecast shown beside the current model: champion pick, calibrated range, accuracy statement
    and how far apart the two forecasts are. `monthly` holds only fully booked months.
    """
    try:
        # A stored result (Prophet challengers included) is used only while it still matches the data; it already holds
        # the next 12 months, so reading it costs nothing.
        result = stored.result if stored is not None else champ.select_champion(monthly, models=_REQUEST_MODELS)
        accuracy = champ.accuracy_statement(result)
        if result.champion is None:
            return {"accuracy": accuracy, "method": None, "forecast": [], "total": None, "vs_current": None}
        fc = stored.forecast.iloc[:horizon_months] if stored is not None else champ.predict(monthly, result, horizon=horizon_months)
    except Exception:  # noqa: BLE001 - an extra panel must never take the forecast down with it
        return {"accuracy": {"status": "unavailable"}, "method": None, "forecast": [], "total": None, "vs_current": None}

    total_expected = float(fc["expected"].sum())
    quarter = champ.quarter_range(fc, result) if horizon_months == champ.HORIZON else None
    diff = (current_expected / total_expected - 1) * 100 if total_expected > 0 else None
    return {
        "accuracy": accuracy,
        "method": result.champion,
        "aligned": bool(fc.index[0] == current_window_start),
        "forecast": [{"x": d, "expected": float(r.expected), "low": None if pd.isna(r.low) else float(r.low),
                      "high": None if pd.isna(r.high) else float(r.high)} for d, r in fc.iterrows()],
        "total": quarter or {"expected": total_expected, "low": None, "high": None, "level_pct": None},
        "vs_current": {"champion_expected": total_expected, "current_expected": current_expected, "current_vs_champion_pct": diff},
    }


def _track_record(block: dict, target: str, booked_monthly: pd.Series, *, scoped: bool) -> dict | None:
    """
    Log this forecast, score earlier ones that have since been fully booked, and report the track record with an explicit
    status: "on" (recording; figures included), "off" (FORECAST_LOG=0) or "unavailable" (the forecast_log table does not
    exist yet, or storage failed). Group-level only (None for filtered views). Best effort: never touches the forecast.
    """
    if not scoped:
        return None
    if not get_settings().forecast_log:
        return {"status": "off"}
    if not (block.get("forecast") and block.get("method")):
        return None
    try:
        from backend.repositories import forecast_log as log_repo

        if not log_repo.available():
            return {"status": "unavailable"}
        total = block.get("total") or {}
        rows = [{"month": f["x"], "horizon": i + 1, "expected": f["expected"], "low": f["low"], "high": f["high"]}
                for i, f in enumerate(block["forecast"])]
        log_repo.record(scope="group", target=target, method=block["method"], origin_month=booked_monthly.index[-1],
                        level_pct=total.get("level_pct"), rows=rows)
        log_repo.score(scope="group", target=target, booked_monthly=booked_monthly)
        return {"status": "on", **log_repo.track(scope="group", target=target)}
    except Exception:  # noqa: BLE001 - e.g. a storage problem
        return {"status": "unavailable"}


def use_champion_headline(horizon_months: int, what_if_active: bool, block: dict) -> bool:
    """
    The measured-accuracy forecast becomes the headline only where it is validated and complete: a measured account,
    the next-quarter view (the horizon its range is calibrated for) and no what-if (which only the current model
    understands). Everywhere else the current model stays the headline and the page says which one it is.
    """
    total = block.get("total") or {}
    return bool(horizon_months == champ.HORIZON and not what_if_active and block.get("aligned")
                and block.get("accuracy", {}).get("status") == "measured"
                and total.get("low") is not None and total.get("high") is not None)


def build(*, filters: dict, target: str, horizon_months: int, brand: str | None, overrides: dict | None,
          average_loan: float) -> dict:
    region, category, fuel = filters.get("region"), filters.get("vehicle_category"), filters.get("fuel_type")
    store = filters.get("store")
    result, error = train_prophet_model(
        category=category, region=region, fuel_type=fuel, brand=brand, dealer_id=store, target=target,
        horizon_days=horizon_months * 31 + 15, interval_width=CONFIDENCE_LEVEL, use_sentiment=False,
        market_overrides=None,
    )
    if error:
        return {"status": "no_data" if "No data" in error else "insufficient_history"}

    fc = result["forecast"].copy()
    fc["ds"] = pd.to_datetime(fc["ds"])

    factor_stats = get_external_factor_stats(region=region)
    net_pct = net_response_pct(overrides, factor_stats)
    future_mask = fc["actual"].isnull()
    if abs(net_pct) >= 0.1:
        multiplier = float(np.clip(1 + net_pct / 100.0, 0.4, 2.5))
        for col in ("yhat", "yhat_lower", "yhat_upper"):
            fc.loc[future_mask, col] = (fc.loc[future_mask, col] * multiplier).clip(lower=0)

    hist = fc[fc["actual"].notna()].copy()
    future = fc[fc["actual"].isnull()].copy()
    if future.empty or hist.empty:
        return {"status": "insufficient_history"}

    start, end = _window(hist, horizon_months)
    future_in = future[(future["ds"] >= start) & (future["ds"] <= end)]
    booked_in = hist[(hist["ds"] >= start) & (hist["ds"] <= end)]
    if future_in.empty:
        return {"status": "horizon_too_short"}

    def month_totals(col: str) -> pd.Series:
        booked = booked_in.set_index("ds")["actual"].resample("MS").sum() if not booked_in.empty else pd.Series(dtype=float)
        return future_in.set_index("ds")[col].resample("MS").sum().add(booked, fill_value=0.0)

    mid, lo, hi = month_totals("yhat"), month_totals("yhat_lower"), month_totals("yhat_upper")
    window = pd.DataFrame({
        "expected": mid,
        "low": (mid - (mid - lo) * _BAND_SHRINK).clip(lower=0),
        "high": mid + (hi - mid) * _BAND_SHRINK,
    })
    expected, low, high = (float(window[c].sum()) for c in ("expected", "low", "high"))

    year_ago = hist[(hist["ds"] >= start - pd.DateOffset(years=1)) & (hist["ds"] <= end - pd.DateOffset(years=1))]["actual"].sum()
    yoy = (expected / float(year_ago) - 1) * 100 if year_ago > 0 else None
    trailing = float(hist[hist["ds"] >= start - pd.DateOffset(months=12)]["actual"].sum()) / 12
    run_rate = expected / horizon_months
    run_rate_delta = (run_rate / trailing - 1) * 100 if trailing > 0 else None

    booked_monthly = champion_store.complete_months(hist.set_index("ds")["actual"])
    booked_monthly = booked_monthly[booked_monthly.index < start]
    history = booked_monthly.tail(13)

    seasonality: dict = {"monthly": None, "weekly": None}
    if "yearly" in fc.columns:
        by_month = fc.groupby(fc["ds"].dt.month)["yearly"].mean()
        seasonality["monthly"] = [{"month": m, "effect": float(by_month.get(m, 0.0))} for m in range(1, 13)]
    if "weekly" in fc.columns:
        by_day = fc.groupby(fc["ds"].dt.dayofweek)["weekly"].mean()
        seasonality["weekly"] = [{"day": d, "effect": float(by_day.get(d, 0.0))} for d in range(7)]

    what_if_active = bool(overrides) and abs(net_pct) >= 0.1
    stored = None
    if not (region or category or fuel or brand or store):     # precomputed results exist for the whole group only
        try:
            stored = champion_store.lookup(require_tenant_id(), target, booked_monthly)
        except Exception:  # noqa: BLE001 - no tenant scope or any storage problem: use the fast path
            stored = None
    block = champion_block(booked_monthly, horizon_months, expected, start, stored)
    block["precomputed"] = stored is not None
    block["track_record"] = _track_record(block, target, booked_monthly, scoped=not (region or category or fuel or brand or store))
    headline = {"expected": expected, "low": low, "high": high, "yoy_pct": yoy, "run_rate": run_rate,
                "run_rate_delta_pct": run_rate_delta, "confidence_pct": int(CONFIDENCE_LEVEL * 100)}
    rows = [{"x": d, "expected": float(r.expected), "low": float(r.low), "high": float(r.high)} for d, r in window.iterrows()]
    current_model = {"expected": expected, "low": low, "high": high}
    source = "current"
    if use_champion_headline(horizon_months, what_if_active, block):
        total = block["total"]
        c_expected = float(total["expected"])
        c_yoy = (c_expected / float(year_ago) - 1) * 100 if year_ago > 0 else None
        c_rate = c_expected / horizon_months
        headline = {"expected": c_expected, "low": float(total["low"]), "high": float(total["high"]), "yoy_pct": c_yoy,
                    "run_rate": c_rate, "run_rate_delta_pct": (c_rate / trailing - 1) * 100 if trailing > 0 else None,
                    "confidence_pct": int(total["level_pct"])}
        rows = [{"x": r["x"], "expected": r["expected"], "low": r["low"], "high": r["high"]} for r in block["forecast"]]
        source = "champion"

    return {
        "status": "ok",
        "target": target,
        "horizon_months": horizon_months,
        "window": {"start": start, "end": end},
        "headline": headline,
        "headline_source": source,
        "freshness": {**(freshness.data_age(hist["ds"].max()) or {}),
                      "past_months": freshness.months_already_over([r["x"] for r in rows])},
        "current_model": current_model,
        "history": [{"x": d, "y": float(v)} for d, v in history.items()],
        "forecast": rows,
        "champion": block,
        "busiest_month": int(window["expected"].idxmax().month),
        "seasonality": seasonality,
        "what_if": {
            "net_pct": net_pct,
            "active": bool(overrides) and abs(net_pct) >= 0.1,
            "value_shift": abs(expected - expected / (1 + net_pct / 100)) if abs(net_pct) >= 0.1 else 0.0,
            "average_loan": average_loan,
            "loan_months": LOAN_MONTHS,
        },
    }
