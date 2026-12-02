"""
Precomputed champion forecasts: the slow part (a Prophet backtest, dozens of model fits) runs when models are
(re)trained, and the page just reads the signed result.

Stored per tenant for the whole group (no filters) and each target, using the signed artifact store in
`backend.ml.artifacts` (no database table). A stored result is only used while it still matches the account's data:
the fingerprint (months, last month, total) must be identical, otherwise the page quietly falls back to the fast
baseline-only champion rather than show a forecast built from old data.

Every function here is safe to call from a request: failures return None, never raise.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from backend.core.config import get_settings
from backend.core.log import get_logger
from backend.ml import artifacts
from backend.ml import champion as champ

log = get_logger(__name__)

KIND = "forecast_champion"
TARGETS = {"units_sold": "units", "total_revenue_incl_tax": "revenue"}
STORED_HORIZON = 12
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Stored:
    fingerprint: tuple
    result: champ.ChampionResult
    forecast: pd.DataFrame        # expected / low / high for the next STORED_HORIZON months
    version: int = SCHEMA_VERSION


def complete_months(daily: pd.Series) -> pd.Series:
    """Monthly totals of FULLY booked months only (a partly booked last month would read as a collapse)."""
    daily = daily.dropna().sort_index()
    if daily.empty:
        return daily
    monthly = daily.resample("MS").sum()
    data_end = daily.index.max()
    month_end = (data_end + pd.offsets.MonthEnd(0)).normalize()
    last_complete = data_end.normalize() >= month_end
    return monthly if last_complete else monthly[monthly.index < data_end.normalize().replace(day=1)]


def fingerprint(monthly: pd.Series) -> tuple:
    if monthly.empty:
        return (0, None, 0.0)
    return (len(monthly), monthly.index[-1].strftime("%Y-%m"), round(float(monthly.sum()), 2))


def same_data(a: tuple, b: tuple) -> bool:
    """Two fingerprints describe the same series: same months, same last month, same total to within rounding noise."""
    return a[0] == b[0] and a[1] == b[1] and abs(a[2] - b[2]) <= max(0.01, abs(b[2]) * 1e-9)


def artifact_name(target: str) -> str | None:
    key = TARGETS.get(target)
    return f"group_{key}" if key else None


def compute(monthly: pd.Series, models: tuple[str, ...] = champ.CANDIDATES, step: int = 3) -> Stored | None:
    """The full champion (Prophet challengers included) and its next-12-months forecast, or None if history is too short."""
    result = champ.select_champion(monthly, models=models, step=step)
    if result.champion is None:
        return None
    forecast = champ.predict(monthly, result, horizon=STORED_HORIZON)
    return Stored(fingerprint=fingerprint(monthly), result=result, forecast=forecast)


def lookup(tenant_id, target: str, monthly: pd.Series) -> Stored | None:
    """The stored champion for this account if it is still current, else None. Never raises."""
    name = artifact_name(target)
    if name is None or monthly.empty:
        return None
    try:
        if not artifacts.artifact_exists(KIND, tenant_id, name):
            return None
        stored = artifacts.load_artifact(artifacts.model_dir(KIND, tenant_id), name)
        if getattr(stored, "version", None) != SCHEMA_VERSION or not same_data(stored.fingerprint, fingerprint(monthly)):
            return None
        return stored
    except Exception:  # noqa: BLE001 - a bad or stale file must never break the page
        log.info("Stored champion unusable; falling back to the fast path", exc_info=True)
        return None


def _log_forecast(target: str, monthly: pd.Series, stored: Stored) -> None:
    """Record the first three forecast months and score earlier ones. Best effort; only when forecast tracking is on."""
    if not get_settings().forecast_log or monthly.empty:
        return
    from backend.repositories import forecast_log as log_repo

    if not log_repo.available():
        return
    level = int(round(stored.result.level * 100)) if stored.result.quarter_factors is not None else None
    rows = [{"month": month, "horizon": i + 1, "expected": float(r.expected),
             "low": None if pd.isna(r.low) else float(r.low), "high": None if pd.isna(r.high) else float(r.high)}
            for i, (month, r) in enumerate(stored.forecast.iloc[:3].iterrows())]
    log_repo.record(scope="group", target=target, method=stored.result.champion, origin_month=monthly.index[-1],
                    level_pct=level, rows=rows)
    log_repo.score(scope="group", target=target, booked_monthly=monthly)


def train_for_tenant(tenant_id, monthly_by_target: dict[str, pd.Series]) -> dict[str, str]:
    """Compute and store the champion for each target. Returns {target: 'ok' | reason}. Never raises."""
    out: dict[str, str] = {}
    for target, monthly in monthly_by_target.items():
        name = artifact_name(target)
        try:
            stored = compute(monthly)
            if stored is None:
                out[target] = "not enough history"
                continue
            artifacts.save_artifact(artifacts.model_dir(KIND, tenant_id), name, stored)
            out[target] = "ok"
            try:
                _log_forecast(target, monthly, stored)
            except Exception:  # noqa: BLE001 - tracking must never fail a retrain
                log.warning("Forecast log write failed for %s", target, exc_info=True)
        except Exception as e:  # noqa: BLE001 - one target failing must not stop the others or the retrain
            log.warning("Champion precompute failed for %s", target, exc_info=True)
            out[target] = f"failed: {type(e).__name__}"
    return out
